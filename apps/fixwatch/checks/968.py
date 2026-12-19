"""#968 corrected: accepted fix (#983) is truthful --demo help; `--demo run` must keep the configured provider (no config -> config-not-found)."""
import os, subprocess, sys, traceback
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))
om = [sys.executable, "-m", "openminion"]
h = subprocess.run(om + ["--help"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
help_text = " ".join(h.stdout.split())
help_ok = "Bare `openminion` launch only" in help_text and "Subcommands such as `run` ignore it" in help_text and "without external credentials" not in help_text
p = subprocess.run(om + ["--demo", "--no-interactive", "run", "Reply with OK"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
run_ok = p.returncode == 2 and "config file not found" in p.stderr.lower()
if not help_ok:
    print(f"BUG: --demo help still promises a demo provider (run rc={p.returncode} config_not_found={run_ok})")
    sys.exit(1)
if not run_ok:
    print(f"control failed: help fixed but `--demo run` without config gave rc={p.returncode}: {p.stderr[-200:]!r}")
    sys.exit(3)
print("FIXED: help describes bare launch only; --demo run without config -> rc=2 config file not found")
sys.exit(0)
