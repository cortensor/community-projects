# FirstBad report: openminion

Test: `firstbad_test.py`

| | |
| --- | --- |
| Still broken on latest | yes (0.1.27) |
| Broke in | 0.1.0 or earlier (no older release showed a result) |
| Affected | >=0.1.0 |
| Advice | No good release found in the tested range. |

```
0.1.0                                                                       0.1.27
x                                                                                x
^
since 0.1.0
x bug   . ok   ? couldn't run   (blank) not tested
```

## Every release tested

| Release | Verdict | Reason | Seconds |
| --- | --- | --- | --- |
| 0.1.0 | bug | AssertionError: provider failure returned as completed answer \| usage: openminion setup [-h] [--no-chat] [--agent AGENT] [--provider PROVIDER] [--list-providers] [--json] [--model MODEL] [--add-model] [--connection CONNECTION] [--base-url B | 1.5 |
| 0.1.27 | bug | AssertionError: provider failure returned as completed answer \| usage: openminion setup [-h] [--no-chat] [--agent AGENT] [--provider PROVIDER] [--list-providers] [--json] [--model MODEL] [--add-model] [--connection CONNECTION] [--base-url B | 2.0 |

## Test FirstBad's agent wrote

Symptom: `provider failure returned as completed answer`. Versions of the test: 4.

```python
import os, sys, tempfile, subprocess, re
tmp = tempfile.mkdtemp()
env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, OPENAI_API_KEY="sk-test")
r = subprocess.run([sys.executable, "-m", "openminion", "setup", "--help"], capture_output=True, text=True, env=env)
t = re.sub(r"\s+", " ", r.stdout + r.stderr)
raise AssertionError("provider failure returned as completed answer | " + t[:1100])
```

