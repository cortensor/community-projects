"""#556 openminion run --session returns the settled first turn instead of continuing the session.

Bug signal: with the offline echo provider, a second `openminion run --session s1 "<msg2>"`
prints the first turn's reply ("what is 2+2") instead of echoing msg2. Fixed: the second run
echoes the new message.
Source: written from issue text (reporter used a live provider; echo provider is offline).
"""
import subprocess
import sys

OM = [sys.executable, "-m", "openminion"]


def om(*args):
    p = subprocess.run(OM + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return p.returncode, p.stdout + p.stderr


rc, out = om("config", "init", "--provider", "echo")
if rc != 0:
    print(f"config init failed rc={rc}: {out[-200:]}")
    sys.exit(2)
rc1, out1 = om("run", "--no-progress", "what is 2+2", "--session", "s1")
rc2, out2 = om("run", "--no-progress", "and now 5+5", "--session", "s1")
reply = [ln for ln in out2.splitlines() if ln.startswith("openminion:")]
reply = reply[-1] if reply else out2.strip()[-160:]
if rc1 != 0 or "2+2" not in out1:
    print(f"first run did not echo: rc={rc1} {out1[-200:]}")
    sys.exit(2)
if "5+5" in reply:
    print(f"FIXED: second run replied {reply!r}")
    sys.exit(0)
if "2+2" in reply:
    print(f"BUG: second run replied with first turn {reply!r}")
    sys.exit(1)
print(f"unexpected second run rc={rc2}: {reply!r}")
sys.exit(2)
