# Open Automation Hub

An early-stage, self-hosted Python toolkit for monitoring websites and automating notifications. The goal is to make small automation workflows accessible without a paid platform.

## Current features (prototype v0.1)

- Monitor multiple HTTP/HTTPS URLs at configurable intervals.
- Detect response-body changes using SHA-256 fingerprints.
- Send change notifications to the terminal or optionally Telegram.
- Persist fingerprints locally across restarts.
- No third-party Python dependencies.

## Quick start

Requires Python 3.10 or newer. Clone or download this repository and open a terminal in its directory.

On Windows PowerShell:

```powershell
Copy-Item config.example.json config.json
python monitor.py
```

On Linux/macOS:

```sh
cp config.example.json config.json
python3 monitor.py
```

Edit `config.json` to choose URLs and the polling interval (minimum 30 seconds). The first successful check establishes a baseline. Stop the monitor with Ctrl+C.

## Optional Telegram notifications

Create a bot using BotFather and obtain your chat ID. Set the environment variables in your terminal before starting the monitor:

```powershell
$env:TELEGRAM_BOT_TOKEN = 'YOUR_TOKEN'
$env:TELEGRAM_CHAT_ID = 'YOUR_CHAT_ID'
python monitor.py
```

On Linux/macOS use `export TELEGRAM_BOT_TOKEN='YOUR_TOKEN'` and `export TELEGRAM_CHAT_ID='YOUR_CHAT_ID'` instead. Never commit credentials or private URLs.

## Tests

```sh
python -m unittest discover -s tests -v
```

## Limitations

This prototype compares entire response bodies, so dynamic content can trigger false positives. It does not render JavaScript, extract individual products, or provide a graphical interface. It is intended for local, single-process use. Monitor only permitted URLs and respect site terms and rate limits.

## Roadmap

- Selective HTML monitoring and filtering
- Structured API data processing
- Additional notification providers
- Configurable automation workflows
- Web dashboard

## Contributing

Issues and pull requests are welcome. Please describe proposed changes and include tests where appropriate.

## License

MIT (select the MIT license when creating the GitHub repository).
