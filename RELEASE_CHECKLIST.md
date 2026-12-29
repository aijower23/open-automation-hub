# Release checklist

Open Automation Hub is a single-user self-hosted tool. Publish a release candidate until real-world usage and supported-platform testing justify a stable release.

## Before publishing

- Confirm the version in monitor.py and CHANGELOG.md is consistent with the intended Git tag (Python reports 0.2.0rc2 for tag v0.2.0-rc.2).
- Run `python -m unittest discover -s tests -v` and `python scripts/demo.py`.
- Confirm CI passes for all supported test jobs, including Windows, the sandboxed Chromium smoke test, and Docker.
- Confirm the source tree includes the editor, editor.js, launchers, monitor, example config, documentation and license.
- Ensure no private configuration, state, history or credentials are included.
- Review changes from the previous release, call out backwards compatibility and known limitations.
- Publish a GitHub prerelease from the tested commit. Leave previous releases intact.

## After publishing

- Test the release ZIP as an independent download: extract, run the offline demo, and start the editor.
- On Windows, verify the double-click editor and monitor launchers using a clean configuration.
- Verify actual notifications with a test account before relying on external providers.
- Invite genuine user feedback; use the issue templates and the beta feedback issue to collect reproducible problems.

For rollback, use the previous tagged source and restore backed-up private config/state. Do not advertise a stable production release until the relevant manual checks and external feedback have been completed.
