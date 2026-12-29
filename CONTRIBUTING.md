# Contributing

Bug reports and pull requests are welcome.

**Reporting a bug.** Include the PyLog3 version, your Windows version, the module's firmware version (Device tab)
and the text from the Messages tab. Remove serial numbers and calibration data you do not want to publish.

**Changing code.**

1. Run `scripts\setup.ps1`, then make your change.
2. Add or update a test and run `.\.venv\Scripts\python.exe -m pytest -q`.
3. Keep these rules:
   - Only the main thread may call Dear PyGui.
   - Instrument drivers must never send a command that writes to the instrument.
   - Write drivers from public documentation or observed serial traffic, not from decompiled software.

**Publishing a release.** Set the version in `src/pylog3/__init__.py`, add its section to
`CHANGELOG.md`, push to `main`, then push a matching tag such as `v0.2.0`. GitHub tests, builds and publishes the zip,
then deletes the releases of older versions. Their tags stay. Publishing and deleting get three tries each. If all three
fail, open the run on the Actions tab: its warnings give the reason, and **Re-run failed jobs** starts it again.

Contributions are accepted under the project's license, GPL-3.0-only.
