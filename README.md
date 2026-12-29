# Open Automation Hub

[![Tests](https://github.com/aijower23/open-automation-hub/actions/workflows/tests.yml/badge.svg)](https://github.com/aijower23/open-automation-hub/actions/workflows/tests.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Monitor public websites, APIs and feeds, filter relevant changes, and send notifications to multiple channels. Open Automation Hub is an early-stage, self-hosted Python toolkit for small automations without a paid platform. It runs locally and needs no account for console notifications.

**[Download a release](https://github.com/aijower23/open-automation-hub/releases)** · [Current source](https://github.com/aijower23/open-automation-hub/archive/refs/heads/main.zip) · [Contribute](CONTRIBUTING.md)

Version 0.2.0-rc.2 is a release candidate for evaluation, not a production-ready service. Earlier versions do not include all features below.

## Use cases

- Track price and availability changes across online stores.
- Monitor public job listings, announcements and property listings.
- Watch documentation, release notes and public status pages.
- Detect changes in public HTTP API responses.

The project is site-independent. Its long-term goal is a modular, self-hosted automation toolkit with configurable triggers, filters and actions. These use cases are examples, not guaranteed compatibility with every website.

## Current features

- Monitor multiple HTTP/HTTPS URLs at configurable intervals.
- Detect response-body changes using SHA-256 fingerprints.
- Send change notifications to the terminal or optionally Telegram.
- Persist fingerprints locally across restarts.
- Selective text, JSON API and RSS/Atom monitoring with new-entry detection.
- Text and numeric entry filters, optional previews and multiple notification providers.
- Local four-step workflow editor and Docker image.
- No third-party runtime Python dependencies for ordinary HTTP monitoring. Optional rendered HTML uses Playwright and Chromium.

## Quick start

### Windows (no terminal commands)

1. Install Python 3.10+ and enable the PATH option if offered.
2. Download and extract the source ZIP for version 0.2.0-rc.2 (or newer). Open the folder containing `editor.py`.
3. Double-click `start-editor.bat`. The local browser editor opens.
4. Add a permitted website or API and choose **console** as the first notification action.
5. Save the workflow and double-click `start-monitor.bat`. Keep both windows open.
6. Refresh the editor's **Recent checks** panel to see the result. The first check establishes a baseline without sending an alert.

For other notification channels, configure the environment variables documented below before starting the monitor. Stop and restart the monitor after editing a workflow.

### Offline demo (all platforms)

From the extracted project folder run:

```sh
python scripts/demo.py
```

The demonstration starts a temporary local JSON catalog, applies a numeric price filter, detects a new matching item, prints a console notification and verifies the saved run history. It uses no external site, API credentials or real configuration files.

### Terminal quick start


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

Edit `config.json` to choose URLs and the polling interval (minimum 30 seconds). Run `python monitor.py --check-config` to validate it without fetching URLs, and `python monitor.py --version` to show the installed version. The first successful check establishes a baseline. Stop the monitor with Ctrl+C.

## Scheduled execution

Run `python monitor.py --once` for a single polling cycle, suitable for cron or Task Scheduler. Use `--config PATH` and `--state PATH` to isolate separate workflows. Keep custom local configuration and state files outside the repository. A failed check returns exit code 1 in one-shot mode; an invalid configuration or state file returns exit code 2.

## Selective monitoring

Optionally add a `patterns` object to your configuration to monitor only matching parts of UTF-8 response bodies:

```json
{
  "interval_seconds": 300,
  "urls": ["https://example.com/"],
  "patterns": {"https://example.com/": "<price>[0-9]+</price>"}
}
```

Patterns use Python regular expressions and compare all full matches in document order. No matches are treated as a failed check, preserving the previous baseline. Use only trusted patterns; complex expressions may be slow. The example is illustrative, not a live product feed.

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

By default the prototype compares entire response bodies, so dynamic content can trigger false positives. Optional regex patterns can reduce this noise. Ordinary HTTP monitoring does not render JavaScript; optional Chromium mode is available. The monitor does not automatically infer product data; users configure extraction rules. It is intended for local, single-process use. Monitor only permitted URLs and respect site terms and rate limits.

## Roadmap

- More CSS selector support and reliable rendering
- Stable entry identifiers and durable event delivery
- Independent schedules and additional action types
- Dashboard execution controls and independent scheduling

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for a reproducible development setup, suggested starter tasks and how to report bugs. For vulnerabilities see [SECURITY.md](SECURITY.md).

If you try the project, feedback about installation, supported use cases and confusing workflow controls is especially valuable. Please do not send private URLs or credentials.

## License

MIT. See LICENSE.

## JSON API monitoring

For a JSON endpoint, add a configuration entry such as:

```json
{
  "urls": ["https://example.com/api/status"],
  "json_paths": {"https://example.com/api/status": ["service", "status"]}
}
```

Use string keys for objects and non-negative integer indices for arrays. An empty path monitors the entire JSON document. Object key order and whitespace do not trigger notifications. Missing paths fail the check without replacing the baseline. Do not combine a regex pattern and a JSON path for the same URL. The example endpoint is illustrative.

## New-entry detection

Add `"new_items": ["https://example.com/api/status"]` to the JSON example above when the selected value is an array. This mode also supports regex matches. It compares unique complete entries against the previous successful snapshot and notifies only when entries appear. Reordering and removal alone do not notify. An entry that disappears and later returns counts as new. The initial snapshot does not notify. Empty extraction results are accepted in this mode; a broken regex may therefore resemble an empty list. Notifications contain the count and source URL by default.

### Filtering and notification details

For URLs in `new_items`, optionally configure `"item_filters": {"https://example.com/api/status": "(?i)available"}` to include only entries whose JSON representation matches the expression. Set `"include_details": true` to include previews of up to ten new entries in each notification. Keep this disabled for sensitive data. Text filters use trusted Python regular expressions. Use numeric conditions (below) for price thresholds.

## RSS and Atom

Add a feed URL to both `urls` and `feeds`. Add it to `new_items` to receive notifications only for newly appearing entries. RSS 2.0 and Atom are supported; entries are compared using their available ID, GUID, title and link fields. Changes to those fields can count as new entries.

## Numeric conditions

For a JSON array monitored in new-item mode, add a condition such as:

```json
"numeric_filters": {
  "https://example.com/api/items": {"path": ["price"], "op": "lt", "value": 100}
}
```

Operators: lt, le, eq, ge, gt. Missing or non-numeric values are excluded. This is a configuration fragment; the URL must also appear in urls, json_paths and new_items.

## Notification channels

Set the environment variable `OAH_NOTIFICATION_CHANNEL` to one of:

| Channel | Environment variables |
| --- | --- |
| telegram (default) | TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID |
| console | None |
| email | SMTP_HOST, SMTP_FROM, SMTP_TO; optional SMTP_PORT (465), SMTP_USER and SMTP_PASSWORD |
| discord | DISCORD_WEBHOOK_URL |
| webhook | OAH_WEBHOOK_URL |

Email uses implicit TLS. Webhooks require HTTPS and receive a JSON object with a message field (Discord receives content instead). The process channel is the default for workflows without explicit actions. Never commit credentials or webhook URLs.

## Docker

Build with `docker build -t open-automation-hub .`. Create a local data directory containing config.json and grant container UID 10001 write access to that directory. Run:

```sh
docker run --rm --mount type=bind,source="$(pwd)/data",target=/data open-automation-hub --once
```

Omit --once for continuous polling. Supply notification credentials using a private environment file outside the repository. The container runs as a non-root user.

### Multiple notification actions

Add an optional mapping to your configuration, using a URL already listed in `urls`:

```json
"actions": {
  "https://example.com/api/status": ["console", "telegram", "email"]
}
```

Actions run in the listed order. Available actions are `console`, `telegram`, `email`, `discord` and `webhook`, each at most once per workflow. Each provider still uses its existing environment variables; explicit Telegram requires both credentials. A failure does not prevent later actions from running. Each action keeps its own last successful snapshot, so successful actions are not repeated on the next poll while an unsuccessful one retries against the current source contents. Partial failures return exit code 1 in one-shot mode. This is snapshot-based retry, not a durable event queue: intermediate changes may be missed and a crash before saving state can duplicate delivery.

## Local browser editor

Run `python editor.py` and open http://127.0.0.1:8765. Create and edit website, regex, HTML, rendered HTML, JSON API or RSS/Atom workflows using four connected form sections: source, extraction, trigger/filter and notification. Set text or numeric conditions for new entries, and adjust the polling interval or preview settings. Expand saved workflows to edit or remove them (at least one valid URL must remain). Advanced JSON remains available. Add notification actions in the fourth section, drag them into order (or use Up/Down), and remove them as needed. An empty action list uses the process default. Restart the monitor after saving. This is a single-user linear workflow editor, not a hosted service or arbitrary drag-and-drop graph builder. Do not expose it through a proxy or public port.

### Recent checks

The monitor records up to 200 recent check results in a file beside the state file (`state.json.history.json` by default). The editor displays the latest 20 matching your configured workflows, including baseline, no change, notification sent, action failure and check failure. Refresh to update. If using a custom state file, pass the same `--state PATH` to both programs. The history contains a URL fingerprint, timestamp, status and limited error type/channel details, not page content or secrets. Keep state/history local; copying history alone does not reconstruct workflow URLs. History is diagnostic, not a durable event queue.

### Integration tests

The test suite includes real local HTTP requests, CLI runs and configuration form submissions. An optional Playwright browser smoke test is run by GitHub Actions; it needs Chromium and Playwright only for development. External notification providers need user-supplied credentials and are unit-tested with mocks, not live accounts.

## Upgrading from v0.1 or 0.2.0-rc.1

1. Stop the monitor and back up your local `config.json` and `state.json`.
2. Download and extract the new source version to a new folder. Copy your local config and state into that folder (or use explicit paths). Keep them private; do not overwrite the backups. Windows users can now use the double-click launchers.
3. Run `python monitor.py --version` and `python monitor.py --check-config`.
4. Start the monitor with the existing state. Unchanged whole-page workflows keep their baseline; new extraction rules establish a fresh baseline on their first successful check. The editor and monitor must use the same state path to display recent results.
5. Run the offline demo and, if notification credentials are configured, verify delivery in a test workflow before relying on it.

This release candidate is intended for evaluation. Third-party notification delivery requires a live account test; optional browser-rendered websites are experimental; arbitrary multi-step automations are not supported yet. To roll back, stop the new monitor and restore the previous source directory together with the backup config and state.

## HTML element monitoring

In the local editor select **HTML elements (CSS)** and enter e.g. `.product-title` or `#catalog > .price`. Or configure:

```json
{
  "urls": ["https://example.com/catalog"],
  "html_selectors": {"https://example.com/catalog": ".product-title"}
}
```

The lightweight parser supports tags, IDs, classes, combinations, descendant spaces and direct-child `>` relationships. It compares normalized UTF-8 text in matching elements; attributes, pseudo-classes, selector lists, hidden-by-CSS detection, and full HTML5 repair are not supported. Script/style/template content is ignored. A selector matching no elements is treated as an error and preserves the previous baseline. New entries and text filters are optional; numeric conditions remain JSON-only.

### Optional JavaScript rendering

Install Playwright into your Python environment and download Chromium:

```sh
python -m pip install playwright==1.58.0
python -m playwright install chromium
```

On supported Linux systems, install browser dependencies with `python -m playwright install --with-deps chromium`. Choose **Dynamic HTML (Chromium)** or add the same URL to `render_js`. The monitor uses a fresh sandboxed browser, waits up to 15 seconds for the first selector match after navigation, and extracts the rendered HTML. It does not handle logins, CAPTCHAs or continuously changing content. Use only trusted, permitted pages. Browser permissions and sandbox support depend on the OS; do not disable the sandbox to run untrusted pages. The standard Docker image does not include Chromium; use a local Python installation for rendered workflows.


## Workflow templates

In the local editor use the template links above the new workflow form to prefill common configurations: whole-page updates, news feeds, new listings, price/availability elements, or JSON API entries. Templates do not save or contact websites. Supply a URL, adapt the sample selector/path where needed, and save the workflow. The monitor contacts the page after you start or restart it. They are site-independent examples, not automatic website detection.
