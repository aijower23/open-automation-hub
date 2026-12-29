# Contributing to Open Automation Hub

We welcome bug reports, documentation improvements and tested feature proposals. This is an early-stage, single-user application, not a hosted workflow platform.

## Get started

1. Fork the repository and clone your fork.
2. Use Python 3.10 or later. Ordinary monitoring and the editor require no extra Python packages.
3. Run `python scripts/demo.py` for a self-contained local workflow.
4. Run `python -m unittest discover -s tests -v`.
5. For UI changes, optionally install Playwright (`python -m pip install playwright==1.58.0`, then `python -m playwright install chromium`) and run `python scripts/browser_smoke.py`.

## Useful first contributions

- Test the editor and launch steps on Windows, macOS or Linux and report a reproducible issue.
- Propose a site-independent monitoring template and a deterministic test fixture.
- Improve accessibility, error messages or explanations of CSS selectors and JSON paths.
- Add edge-case coverage for public RSS or JSON inputs using local fixtures.

Open an issue to discuss larger changes before implementation. Work on a branch and submit a pull request explaining the use case, behavior, limitations and tests. Keep requests small enough to review; correctness and genuine usefulness matter more than activity counts.

Do not commit credentials, private URLs, local state, downloaded page content or user-specific configuration. Use mock providers and local fixtures for tests. Respect site terms and rate limits. See [SECURITY.md](SECURITY.md) for private vulnerability reports.
