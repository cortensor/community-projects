"""#557 Shared Python 3.11 CI failure in execution allowlist tests.

Accepted fix #558: the exec safe-bin trusted-directory default gains /usr/lib/cargo/bin/coreutils, where
Ubuntu 26.04's /usr/bin/whoami and /usr/bin/echo symlinks resolve. Static: this host cannot reproduce the
Ubuntu symlink layout. Bug: the default lacks it. Fixed: present, and the old three stay.
"""
import os
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.tools.exec.constants import EXEC_SAFE_BIN_TRUSTED_DIRS_DEFAULT as dirs

if not {"/bin", "/usr/bin", "/usr/local/bin"} <= set(dirs):
    print(f"unexpected default: {sorted(dirs)}")
    sys.exit(3)
if "/usr/lib/cargo/bin/coreutils" in dirs:
    print(f"FIXED: trusted dirs {sorted(dirs)}")
    sys.exit(0)
print(f"BUG: rust-coreutils dir missing from trusted dirs {sorted(dirs)}")
sys.exit(1)
