I checked this against 2 of 28 releases of `openminion` with [FirstBad](https://github.com/Investorquab/firstbad).

- **Still broken on latest:** yes (0.1.27)
- **Broke in:** 0.1.0 or earlier (no older release showed a result)
- **Affected:** >=0.1.0
- **Advice:** No good release found in the tested range.

<details><summary>Test used</summary>

```python
import os, sys, tempfile, subprocess, re
tmp = tempfile.mkdtemp()
env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, OPENAI_API_KEY="sk-test")
r = subprocess.run([sys.executable, "-m", "openminion", "setup", "--help"], capture_output=True, text=True, env=env)
t = re.sub(r"\s+", " ", r.stdout + r.stderr)
raise AssertionError("provider failure returned as completed answer | " + t[:1100])
```

</details>
