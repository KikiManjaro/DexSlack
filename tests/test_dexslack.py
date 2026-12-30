"""Offline tests: pydexcom and slack_sdk are replaced by local fakes."""

from datetime import datetime
from types import SimpleNamespace

import pytest

import DexSlack

ENV = {"DEXCOM_USERNAME": "dex-user", "DEXCOM_PASSWORD": "dex-pass", "SLACK_TOKEN": "xoxb-test"}


def make_reading(value=145, trend=2, moment=datetime(2026, 12, 30, 12, 34)):
    return SimpleNamespace(value=value, trend=trend, datetime=moment)


def patch_dexcom(monkeypatch, value=None, error=None):
    created = []

    class Fake:
        def __init__(self, *args, **kwargs):
            created.append((args, kwargs))

        def get_latest_glucose_reading(self):
            if error is not None:
                raise error
            return value

    monkeypatch.setattr(DexSlack, "Dexcom", Fake)
    return created


def patch_slack(monkeypatch, response=None, error=None):
    calls = []

    class Fake:
        def __init__(self, token=None):
            calls.append(("init", token))

        def api_call(self, **kwargs):
            calls.append(("api_call", kwargs))
            if error is not None:
                raise error
            return {"ok": True} if response is None else response

    monkeypatch.setattr(DexSlack, "WebClient", Fake)
    return calls


@pytest.mark.parametrize("value,expected", [
    (60, ":skull:"), (61, ":worried:"), (72, ":worried:"), (73, ":smile:"),
    (130, ":smile:"), (131, ":slightly_smiling_face:"), (199, ":slightly_smiling_face:"),
    (200, ":hot_face:"), (300, ":hot_face:"),
])
def test_get_icon(value, expected):
    assert DexSlack.get_icon(value) == expected


@pytest.mark.parametrize("trend,expected", [
    (1, ":arrow_double_up:"), (2, ":arrow_up:"), (3, ":arrow_upper_right:"),
    (4, ":arrow_right:"), (5, ":arrow_lower_right:"), (6, ":arrow_down:"),
    (7, ":arrow_double_down:"), (0, ""), (8, ""), (9, ""), (None, ""),
    ("2", ":arrow_up:"), ("nope", ""),
])
def test_trend_arrow(trend, expected):
    assert DexSlack.trend_arrow(trend) == expected


def test_format_status_with_trend():
    text, emoji = DexSlack.format_status(145, 2, datetime(2026, 12, 30, 12, 34))
    assert text == "Glycemie a 12h34m: 145 :arrow_up:"
    assert emoji == ":slightly_smiling_face:"


def test_format_status_without_trend_keeps_original_shape():
    text, emoji = DexSlack.format_status(100, 8, datetime(2026, 12, 30, 8, 5))
    assert text == "Glycemie a 8h5m: 100"
    assert emoji == ":smile:"


def test_reading_time_handles_both_pydexcom_attributes():
    moment = datetime(2026, 1, 2, 3, 4)
    assert DexSlack.reading_time(SimpleNamespace(datetime=moment)) is moment
    assert DexSlack.reading_time(SimpleNamespace(time=moment)) is moment
    assert isinstance(DexSlack.reading_time(SimpleNamespace()), datetime)


def test_load_config_env_wins_and_constants_fallback(monkeypatch):
    monkeypatch.setattr(DexSlack, "username", "const-user")
    monkeypatch.setattr(DexSlack, "password", "const-pass")
    monkeypatch.setattr(DexSlack, "slack_token", "const-token")
    assert DexSlack.load_config({"DEXCOM_USERNAME": "env-user"}) == {
        "username": "env-user", "password": "const-pass", "slack_token": "const-token",
    }
    assert DexSlack.load_config({}) == {
        "username": "const-user", "password": "const-pass", "slack_token": "const-token",
    }
    assert DexSlack.load_config({"DEXCOM_USERNAME": ""})["username"] == "const-user"


def test_missing_config_reports_placeholders():
    config = {"username": "YOUR_USERNAME", "password": "", "slack_token": "xoxb"}
    assert DexSlack.missing_config(config) == ["DEXCOM_USERNAME", "DEXCOM_PASSWORD"]
    config = {"username": "u", "password": "p", "slack_token": "YOU_SLACK_TOKEN"}
    assert DexSlack.missing_config(config) == ["SLACK_TOKEN"]
    assert DexSlack.missing_config(config, require_slack=False) == []


def test_make_dexcom_legacy_positional_api(monkeypatch):
    created = patch_dexcom(monkeypatch)
    monkeypatch.setattr(DexSlack, "Region", None)
    DexSlack.make_dexcom({"username": "u", "password": "p"})
    assert created[0] == (("u", "p"), {"ous": True})


@pytest.mark.skipif(DexSlack.Region is None, reason="pydexcom 0.2 has no Region")
def test_make_dexcom_modern_keyword_api(monkeypatch):
    created = patch_dexcom(monkeypatch)
    DexSlack.make_dexcom({"username": "u", "password": "p"})
    assert created[0][0] == ()
    assert created[0][1] == {"username": "u", "password": "p", "region": DexSlack.Region.OUS}


@pytest.mark.parametrize("value,previous,threshold,expected", [
    (145, None, 10, True), (145, 145, 0, True), (145, 145, -1, True),
    (148, 145, 10, False), (155, 145, 10, True), (135, 145, 10, True),
])
def test_should_publish(value, previous, threshold, expected):
    assert DexSlack.should_publish(value, previous, threshold) is expected


def test_read_write_last_value(tmp_path):
    path = tmp_path / "last"
    assert DexSlack.read_last_value(path) is None
    DexSlack.write_last_value(path, 145)
    assert path.read_text(encoding="utf-8").strip() == "145"
    assert DexSlack.read_last_value(path) == 145.0
    path.write_text("not a number", encoding="utf-8")
    assert DexSlack.read_last_value(path) is None


def test_main_dry_run_never_calls_slack(monkeypatch, tmp_path, capsys):
    patch_dexcom(monkeypatch, value=make_reading())
    calls = patch_slack(monkeypatch)
    state = tmp_path / "last"
    code = DexSlack.main(["--dry-run", "--state-file", str(state)], environ=ENV)
    out = capsys.readouterr().out
    assert code == 0
    assert "publication=oui" in out
    assert "Glycemie a 12h34m: 145 :arrow_up:" in out
    assert calls == []
    assert not state.exists()


def test_main_publishes_and_writes_state(monkeypatch, tmp_path, capsys):
    patch_dexcom(monkeypatch, value=make_reading())
    calls = patch_slack(monkeypatch)
    state = tmp_path / "last"
    code = DexSlack.main(["--state-file", str(state)], environ=ENV)
    assert code == 0
    api_calls = [payload for kind, payload in calls if kind == "api_call"]
    assert len(api_calls) == 1
    assert api_calls[0]["api_method"] == "users.profile.set"
    assert api_calls[0]["json"]["profile"] == {
        "status_text": "Glycemie a 12h34m: 145 :arrow_up:",
        "status_emoji": ":slightly_smiling_face:",
    }
    assert state.read_text(encoding="utf-8").strip() == "145"
    assert "Statut Slack mis a jour" in capsys.readouterr().out


def test_main_threshold_skips_then_publishes(monkeypatch, tmp_path, capsys):
    state = tmp_path / "last"
    state.write_text("145\n", encoding="utf-8")
    patch_dexcom(monkeypatch, value=make_reading(value=152))
    calls = patch_slack(monkeypatch)
    code = DexSlack.main(["--threshold", "10", "--state-file", str(state)], environ=ENV)
    assert code == 0
    assert calls == []
    assert "Statut inchange" in capsys.readouterr().out
    assert state.read_text(encoding="utf-8").strip() == "145"

    patch_dexcom(monkeypatch, value=make_reading(value=156))
    calls = patch_slack(monkeypatch)
    code = DexSlack.main(["--threshold", "10", "--state-file", str(state)], environ=ENV)
    assert code == 0
    assert [kind for kind, _ in calls] == ["init", "api_call"]
    assert state.read_text(encoding="utf-8").strip() == "156"
    assert "Statut Slack mis a jour" in capsys.readouterr().out


def test_main_missing_config_returns_2(monkeypatch, capsys):
    calls = patch_slack(monkeypatch)
    assert DexSlack.main([], environ={}) == 2
    err = capsys.readouterr().err
    assert "DEXCOM_USERNAME" in err and "SLACK_TOKEN" in err
    assert calls == []


def test_main_negative_threshold_returns_2(capsys):
    assert DexSlack.main(["--threshold", "-1"], environ=ENV) == 2
    assert "--threshold" in capsys.readouterr().err


def test_main_dexcom_error_returns_1(monkeypatch, tmp_path, capsys):
    patch_dexcom(monkeypatch, error=RuntimeError("bad credentials"))
    assert DexSlack.main(["--state-file", str(tmp_path / "last")], environ=ENV) == 1
    assert "Erreur Dexcom" in capsys.readouterr().err


def test_main_no_reading_returns_1(monkeypatch, tmp_path, capsys):
    patch_dexcom(monkeypatch, value=None)
    assert DexSlack.main(["--state-file", str(tmp_path / "last")], environ=ENV) == 1
    assert "Aucune glycemie" in capsys.readouterr().err


@pytest.mark.parametrize("slack,expected", [
    ({"response": {"ok": False, "error": "invalid_auth"}}, "invalid_auth"),
    ({"error": RuntimeError("network down")}, "network down"),
])
def test_main_slack_error_returns_1(monkeypatch, tmp_path, capsys, slack, expected):
    patch_dexcom(monkeypatch, value=make_reading())
    patch_slack(monkeypatch, **slack)
    state = tmp_path / "last"
    assert DexSlack.main(["--state-file", str(state)], environ=ENV) == 1
    err = capsys.readouterr().err
    assert "Erreur Slack" in err and expected in err
    assert not state.exists()


def test_main_reads_state_file_from_environment(monkeypatch, tmp_path):
    state = tmp_path / "env-state"
    patch_dexcom(monkeypatch, value=make_reading())
    patch_slack(monkeypatch)
    code = DexSlack.main([], environ=dict(ENV, DEXSLACK_STATE_FILE=str(state)))
    assert code == 0
    assert state.read_text(encoding="utf-8").strip() == "145"
