"""Publish the latest Dexcom glucose reading as a Slack status.

Credentials come from environment variables when set, with a fallback to the
historical constants below. --dry-run never calls Slack.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from pydexcom import Dexcom
from slack_sdk import WebClient

try:
    from pydexcom import Region
except ImportError:  # pydexcom 0.2 uses a plain ous boolean
    Region = None

# Historical constants, kept for compatibility with existing installs.
username = "YOUR_USERNAME"
password = "YOUR_PASSWORD"
slack_token = "YOU_SLACK_TOKEN"

DEFAULT_STATE_FILE = Path.home() / ".dexslack_last_value"
PLACEHOLDERS = {
    "username": ("DEXCOM_USERNAME", "YOUR_USERNAME"),
    "password": ("DEXCOM_PASSWORD", "YOUR_PASSWORD"),
    "slack_token": ("SLACK_TOKEN", "YOU_SLACK_TOKEN"),
}
TREND_SHORTCODES = {
    1: ":arrow_double_up:", 2: ":arrow_up:", 3: ":arrow_upper_right:", 4: ":arrow_right:",
    5: ":arrow_lower_right:", 6: ":arrow_down:", 7: ":arrow_double_down:",
}


def load_config(environ=None):
    """Read DEXCOM_USERNAME, DEXCOM_PASSWORD and SLACK_TOKEN from the
    environment, falling back to the historical module constants."""
    env = os.environ if environ is None else environ
    return {
        "username": env.get("DEXCOM_USERNAME") or username,
        "password": env.get("DEXCOM_PASSWORD") or password,
        "slack_token": env.get("SLACK_TOKEN") or slack_token,
    }


def missing_config(config, require_slack=True):
    """Return the names of settings still empty or left at their placeholder."""
    keys = ["username", "password"] + (["slack_token"] if require_slack else [])
    return [PLACEHOLDERS[k][0] for k in keys if not config[k] or config[k] == PLACEHOLDERS[k][1]]


def make_dexcom(config):
    """Build a Dexcom client for pydexcom 0.2 (ous=True) and 0.4+ (Region.OUS)."""
    if Region is not None:
        return Dexcom(username=config["username"], password=config["password"], region=Region.OUS)
    return Dexcom(config["username"], config["password"], ous=True)


def get_icon(gly):
    """Return the Slack status emoji for a glucose value in mg/dL."""
    if gly <= 60:
        return ":skull:"
    if gly <= 72:
        return ":worried:"
    if gly <= 130:
        return ":smile:"
    if gly >= 200:
        return ":hot_face:"
    return ":slightly_smiling_face:"


# Historical name kept for compatibility.
getIcon = get_icon


def trend_arrow(trend):
    """Map a Dexcom trend code (1 to 7) to an ASCII Slack emoji shortcode.

    Codes 0, 8 and 9 (unknown, not computable, out of range) and None return
    an empty string. Shortcodes stay ASCII: no Unicode arrow in the source.
    """
    try:
        code = int(trend)
    except (TypeError, ValueError):
        return ""
    return TREND_SHORTCODES.get(code, "")


def format_status(value, trend, moment):
    """Build (status_text, status_emoji) from a glucose value, trend and time.

    The text keeps the original "Glycemie a 12h34m: 145" format and appends
    the trend shortcode when known, for example ":arrow_up:".
    """
    text = f"Glycemie a {moment.hour}h{moment.minute}m: {value}"
    arrow = trend_arrow(trend)
    return (f"{text} {arrow}", get_icon(value)) if arrow else (text, get_icon(value))


def reading_time(reading):
    """Return the reading timestamp across pydexcom .datetime and .time."""
    moment = getattr(reading, "datetime", None) or getattr(reading, "time", None)
    return moment if moment is not None else datetime.now()


def should_publish(value, previous, threshold):
    """Publish when there is no previous value, threshold is zero or less,
    or the value moved by at least threshold since the last publication."""
    if previous is None or threshold <= 0:
        return True
    return abs(value - previous) >= threshold


def read_last_value(path):
    """Read the last published glucose value from a one-number file, or None."""
    try:
        return float(Path(path).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def write_last_value(path, value):
    """Persist the last published value; a write failure is only a warning."""
    try:
        Path(path).write_text(f"{value}\n", encoding="utf-8")
    except OSError as exc:
        print(f"Avertissement: etat non enregistre ({exc})", file=sys.stderr)


def build_parser():
    """CLI options; no argument keeps the historical behaviour."""
    parser = argparse.ArgumentParser(description="Publie la glycemie Dexcom dans le statut Slack.")
    parser.add_argument("--dry-run", action="store_true",
                        help="affiche le statut calcule et la decision sans appeler Slack")
    parser.add_argument("--threshold", type=float, default=0, metavar="MG_DL",
                        help="ne publie que si la valeur a bouge d'au moins MG_DL (0: toujours)")
    parser.add_argument("--state-file", default=None,
                        help="fichier de la derniere valeur publiee (defaut: DEXSLACK_STATE_FILE)")
    return parser


def fail(message, code=1):
    """Print a readable error on stderr and return the exit code."""
    print(message, file=sys.stderr)
    return code


def main(argv=None, environ=None):
    """Run one publication cycle.

    Return 0 on success (published, skipped or dry-run), 1 on Dexcom or Slack
    error and 2 on missing or invalid configuration.
    """
    args = build_parser().parse_args(argv)
    env = os.environ if environ is None else environ
    config = load_config(env)
    missing = missing_config(config, require_slack=not args.dry_run)
    if missing:
        return fail("Configuration manquante: " + ", ".join(missing), 2)
    if args.threshold < 0:
        return fail("--threshold doit etre positif ou nul", 2)

    try:
        reading = make_dexcom(config).get_latest_glucose_reading()
    except Exception as exc:
        return fail(f"Erreur Dexcom: {exc}")
    if reading is None:
        return fail("Aucune glycemie recente renvoyee par Dexcom")

    value = int(reading.value)
    status_text, status_emoji = format_status(
        value, getattr(reading, "trend", None), reading_time(reading)
    )
    state_file = args.state_file or env.get("DEXSLACK_STATE_FILE") or str(DEFAULT_STATE_FILE)
    previous = read_last_value(state_file)
    publish = should_publish(value, previous, args.threshold)

    if args.dry_run:
        print(f"dry-run: publication={'oui' if publish else 'non'}")
        print(f"dry-run: status_text={status_text!r} status_emoji={status_emoji!r}")
        return 0
    if not publish:
        print(
            f"Statut inchange: glycemie {value}, delta {abs(value - previous):g} "
            f"< seuil {args.threshold:g} (derniere publiee: {previous:g})"
        )
        return 0

    try:
        response = WebClient(token=config["slack_token"]).api_call(
            api_method="users.profile.set",
            json={"profile": {"status_text": status_text, "status_emoji": status_emoji}},
        )
        if response is not None and response.get("ok") is False:
            raise RuntimeError(f"Slack a refuse la mise a jour: {response.get('error', 'inconnue')}")
    except Exception as exc:
        return fail(f"Erreur Slack: {exc}")

    write_last_value(state_file, value)
    print(f"Statut Slack mis a jour: {status_text} ({status_emoji})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
