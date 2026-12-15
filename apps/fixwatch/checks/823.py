"""#823 SSM transport can leave dispatched attempts unfinished or mark failed/missing-code invocations succeeded.

Accepted fix: PR #828 (merged to dev 2026-11-21, f1eaab9): malformed/missing/contradictory terminal
facts become RuntimeError("SSM command terminal status invalid ...") or ("SSM command outcome is
unknown ..."), including the Failed ResponseCode=-1 sentinel.
Bug signal: SsmTransport.run raises uncaught TypeError/KeyError on malformed invocations, reports
rc=0 for Success-without-ResponseCode / Failed-with-ResponseCode-0, reports Failed/-1 as a real exit
code, or turns None stdout into "None".
Fixed: none of those; each case raises that SSM RuntimeError. Any other exception exits 3 (no verdict).
Not checked: persisted attempt/claim release, repeated-plan idempotency (need OpsService).
Source: reporter's snippet adapted, fake boto client, no network. Messages per 0.1.27 transports/ssm.py.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.modules.runtime.credentials import resolve_credential_ref
from openminion.tools.ops.contracts import OpsConfig
from openminion.tools.ops.transports import SsmTransport

cred = resolve_credential_ref(
    "ops-test", scope_kind="tool_family", scope_id="ops", env_name="OPENMINION_OPS_TEST"
)
target = OpsConfig.model_validate(
    {"targets": [{
        "target_id": "node", "kind": "ssm", "credential_ref": cred,
        "account_id": "123456789012", "region": "us-west-2",
        "managed_node_id": "mi-123", "document_name": "AWS-RunShellScript",
    }]}
).targets[0]

bugs, raised = [], set()
for label, invocation in [
    ("success_no_rc", {"Status": "Success", "StandardOutputContent": None, "StandardErrorContent": None}),
    ("cancelled_none_rc", {"Status": "Cancelled", "ResponseCode": None}),
    ("failed_rc0", {"Status": "Failed", "StatusDetails": "Failed", "ResponseCode": 0, "StandardOutputContent": "step output"}),
    ("missing_status", {}),
    ("failed_rc_minus1", {"Status": "Failed", "StatusDetails": "Failed", "ResponseCode": -1}),
]:
    class Client:
        def send_command(self, **kwargs):
            return {"Command": {"CommandId": "cmd-1"}}

        def get_command_invocation(self, **kwargs):
            return invocation

        def cancel_command(self, **kwargs):
            pass

    transport = SsmTransport(lambda _r: "prof", client_factory=lambda _t, _p: Client(), sleep=lambda _s: None)
    try:
        res = transport.run(target, ("true",), timeout_seconds=1)
    except (TypeError, KeyError) as exc:
        if "ssm" not in traceback.extract_tb(exc.__traceback__)[-1].filename.lower():
            print(f"unexpected {type(exc).__name__} for {label} outside the SSM transport: {exc}")
            sys.exit(3)  # e.g. a changed run() signature, not the malformed-invocation bug
        bugs.append(f"{label} raised {type(exc).__name__}")
        continue
    except RuntimeError as exc:
        msg = str(exc)
        if "SSM" in msg and ("invalid" in msg or "unknown" in msg):
            raised.add(label)
            continue  # the #828 bounded failure OpsService handles
        print(f"unexpected RuntimeError for {label}: {msg[:200]}")
        sys.exit(3)
    if res.stdout == "None":
        bugs.append(f"{label} stdout='None'")
    if label == "failed_rc_minus1":
        bugs.append(f"failed_rc_minus1 reported as exit {res.return_code}")
    if label in ("success_no_rc", "failed_rc0") and res.return_code == 0 and not res.cancelled and not res.timed_out:
        bugs.append(f"{label} rc=0")

if bugs:
    print("BUG: " + "; ".join(bugs))
    sys.exit(1)
if len(raised) != 5:
    print(f"no bug seen, but only {sorted(raised)} raised the SSM RuntimeError")
    sys.exit(3)
print("FIXED: all 5 malformed/contradictory SSM invocations raise the SSM invalid/unknown-outcome RuntimeError")
sys.exit(0)
