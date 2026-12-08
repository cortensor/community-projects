# Release Notes - PinBump

## v0.1.0 - 2026-12-07
- Initial release for Cortensor Hackathon #5 (OpenMinion 0.1 Python SDK)
- `pinbump <path> --plan`: no-model list of CHANGELOG entries that name APIs the project uses
- Full run: analyst agent + skeptic subagent, `UPGRADE_REPORT.md`, CI-friendly exit codes
- `--apply`: agent requests the pin change through a dangerous `WRITE_SAFE` tool; human approves; file read back
- `pinbump setup <provider>`: project-local OpenMinion config under `./.om`
