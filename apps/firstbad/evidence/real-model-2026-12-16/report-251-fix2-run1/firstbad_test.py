import os, sys, tempfile, subprocess, re
tmp = tempfile.mkdtemp()
env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, OPENAI_API_KEY="sk-test")
r = subprocess.run([sys.executable, "-m", "openminion", "setup", "--help"], capture_output=True, text=True, env=env)
t = re.sub(r"\s+", " ", r.stdout + r.stderr)
raise AssertionError("provider failure returned as completed answer | " + t[:1100])
