import subprocess, sys, os, tempfile
base = tempfile.mkdtemp(dir=os.getcwd())
env = dict(os.environ)
for k in ("HOME", "USERPROFILE"):
    env[k] = base
out = []
for args in (["setup", "--help"], ["--help"]):
    p = subprocess.run([sys.executable, "-m", "openminion"] + args, capture_output=True, text=True, env=env, cwd=base, timeout=60)
    out.append((args, p.returncode, p.stdout[-1800:], p.stderr[-800:]))
raise AssertionError(repr(out))
