"""Working example: audit the intentionally broken sample repo.

Run from the repo root:  python examples/audit_broken_sample.py
Expected: NO-GO, 15/100, hardcoded credential flagged.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from app import audit_submission, deadline_status  # noqa: E402

if __name__ == "__main__":
    root = Path(__file__).parent.parent
    print(audit_submission(str(root / "sample-broken-repo")))
    print(deadline_status())
