# Expected answers, written before the runs (2026-12-16 02:33:27Z)

Planned: exactly two runs per issue, all four reported.

| Issue | Package | Reported | Range | Broke in | Fixed in | Source |
| --- | --- | --- | --- | --- | --- | --- |
| OpenMinion/openminion#251 | openminion | 0.1.4 | from 0.1.0 | 0.1.1 or earlier | 0.1.5 | keyless demo |
| pallets/click#3458 | click | 8.4.0 | from 8.0.0 | 8.4.0 | 8.4.1 | the issue, click's changelog, and the check below |

The click issue includes a full reproduction script and names a good and a bad release, so it is an easy case.

The reporter's script (one option, run by hand, no model):

```
8.1.8 0 default: {'value': 'cli', 'source': <ParameterSource.COMMANDLINE: 1>}
8.3.3 0 default: {'value': 'cli', 'source': <ParameterSource.COMMANDLINE: 2>}
8.4.0 0 default: {'value': 'cli', 'source': None}
8.4.1 0 default: {'value': 'cli', 'source': <ParameterSource.COMMANDLINE: 2>}
8.5.1 0 default: {'value': 'cli', 'source': <ParameterSource.COMMANDLINE: 2>}
```
