# DexSlack
A simple and nice way to display Dexcom G4/G5/G6 informations on Slack status

![Exemple](https://i.imgur.com/p57N9CZ.png)

## Setup
You will need to install :

- [pydexcom](https://github.com/gagebenne/pydexcom) by gagebenne
- [slack_sdk](https://github.com/slackapi/python-slack-sdk) by slackapi

```
pip install pydexcom slack_sdk
```

## Configuration
Credentials can be provided with environment variables instead of editing the script:

- `DEXCOM_USERNAME`: Dexcom Share username
- `DEXCOM_PASSWORD`: Dexcom Share password
- `SLACK_TOKEN`: Slack token allowed to call `users.profile.set`
- `DEXSLACK_STATE_FILE`: optional file storing the last published value (default `~/.dexslack_last_value`)

When a variable is not set, the script falls back to the historical `username`, `password` and `slack_token` constants, so an existing crontab keeps working. The Dexcom region remains outside the US (OUS), as before.

Put the secrets in a file readable only by your user (`chmod 600 ~/.config/dexslack.env`):

```
export DEXCOM_USERNAME="your username"
export DEXCOM_PASSWORD="your password"
export SLACK_TOKEN="xoxp-..."
```

## Usage
Run `DexSlack.py` with [python3](https://www.python.org/) and [cron](https://en.wikipedia.org/wiki/Cron):

```
# every 5 minutes, publish only when the value moves by 10 mg/dL or more
*/5 * * * * . $HOME/.config/dexslack.env && /usr/bin/python3 $HOME/DexSlack/DexSlack.py --threshold 10
```

Options:

- `--dry-run`: print the computed status text, emoji and publication decision without calling Slack and without writing the state file.
- `--threshold MG_DL`: publish only when the value moved by at least MG_DL since the last publication (default 0: always publish).
- `--state-file PATH`: file storing the last published value, used by `--threshold`.

With `--threshold` the status is left untouched while the value stays inside the threshold, so its timestamp can be older than the last reading.

## Tests
```
pip install pytest
pytest -q
```

Tests run offline: `pydexcom` and `slack_sdk` are replaced by local fakes.

## Contributing
Contributions are not needed for this project. Feel free to contribute if you want.

[![Buy Me a Coffee](https://img.buymeacoffee.com/api/?url=aHR0cHM6Ly9pbWcuYnV5bWVhY29mZmVlLmNvbS9hcGkvP3VybD1hSFIwY0hNNkx5OWpaRzR1WW5WNWJXVmhZMjltWm1WbExtTnZiUzkxY0d4dllXUnpMM0J5YjJacGJHVmZjR2xqZEhWeVpYTXZNakF5TVM4d015ODBZekkwT0RnNE1XWmxOVE5pWmprM1lUa3pOV1kxWm1NNFlqRXpPV1EyTWk1d2JtYz0mc2l6ZT0zMDAmbmFtZT1raWtpbWFuamFybw==&creator=kikimanjaro&is_creating=creating%20mobile%20apps%20and%20plugins&design_code=1&design_color=%23ff813f&slug=kikimanjaro)](https://www.buymeacoffee.com/kikimanjaro)
