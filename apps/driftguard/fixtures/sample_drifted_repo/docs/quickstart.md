# Sample CLI Quickstart

Read `docs/quickstart.md` first, or jump straight to `docs/legacy-guide.md`.

## CLI Usage

Valid usage:

```bash
samplecli inspect --name demo --format json
samplecli inspect --name <project>
```

Drifted usage (missing `--name`, invalid `--unknown-flag`):

```bash
samplecli inspect demo --unknown-flag
```

## Python SDK

```python
from samplecli import AuditEngine
from samplecli import LegacyRunner
```
