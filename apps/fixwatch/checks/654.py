"""#654 Kubernetes exec can leave a dispatched attempt unfinished when the exit status is missing.

Accepted fix #798: KubernetesTransport.run reads the terminal status through _read_return_code; a missing
(None), malformed (non-int) or unreadable (property raises TypeError, as kubernetes 36.0.3 does) status
becomes RuntimeError("Kubernetes exec terminal status invalid: ..."). Bug: a raw TypeError escapes, or
None/"7" are turned into a real exit code. Controls: exit 0 and exit 7 come back unchanged.
Not checked: OpsService attempt persistence. Fake client and stream, no cluster.
"""
import os
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from types import SimpleNamespace

from openminion.modules.runtime.credentials import resolve_credential_ref
from openminion.tools.ops.contracts import OpsConfig
from openminion.tools.ops.transports import KubernetesTransport

cred = resolve_credential_ref("ops-test", scope_kind="tool_family", scope_id="ops", env_name="OPENMINION_OPS_TEST")
target = OpsConfig.model_validate(
    {"targets": [{"target_id": "pod", "kind": "kubernetes", "credential_ref": cred,
                  "context": "ctx", "namespace": "ns", "pod": "web-0"}]}
).targets[0]

_UNREADABLE = object()


class Resp:
    def __init__(self, code):
        self._code = code

    @property
    def returncode(self):
        if self._code is _UNREADABLE:
            raise TypeError("'NoneType' object is not subscriptable")
        return self._code

    def run_forever(self, timeout):
        pass

    def is_open(self):
        return False

    def read_stdout(self):
        return "out"

    def read_stderr(self):
        return ""

    def close(self):
        pass


def run(code):
    transport = KubernetesTransport(
        lambda _ref: "kubeconfig",
        client_factory=lambda _t, _p: SimpleNamespace(connect_get_namespaced_pod_exec=object()),
        stream_call=lambda *a, **k: Resp(code),
    )
    return transport.run(target, ("true",), timeout_seconds=1)


for good in (0, 7):
    if run(good).return_code != good:
        print(f"control failed: exit {good}")
        sys.exit(3)

bugs, fixed = [], []
for label, code in [("unreadable", _UNREADABLE), ("missing", None), ("string", "7")]:
    try:
        res = run(code)
        bugs.append(f"{label} -> rc={res.return_code}")
    except TypeError as exc:
        bugs.append(f"{label} raised raw TypeError: {exc}")
    except RuntimeError as exc:
        if "terminal status invalid" in str(exc):
            fixed.append(label)
        else:
            print(f"unexpected RuntimeError for {label}: {exc}")
            sys.exit(3)
if bugs:
    print(f"BUG: {bugs}")
    sys.exit(1)
print(f"FIXED: {fixed} raise 'terminal status invalid'; exit 0/7 controls kept")
sys.exit(0)
