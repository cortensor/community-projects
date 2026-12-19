"""#663 Reject malformed RPC nonce values during blockchain preparation and send checks.

Accepted fix: PR #799 (merged to dev 2026-11-19, b634792): both pending-nonce reads (prepare and the
pre-sign send check) go through _pending_nonce, which raises _RpcFailure("chain_read") for bool,
float, null and negative values.
Bug signal: _build_prepared_transaction prepares a transaction from a pending nonce of true / 1.75 /
-1, or _validate_send_state treats a pending nonce of true as matching nonce 1.
Fixed: every malformed nonce (true, 1.75, None, -1) is rejected with _RpcFailure("chain_read") in
both places, while the controls (prepare nonce 9; send check with matching nonce 9) still pass.
Any other exception is not counted as a rejection: exit 3 unless some case was accepted (BUG).
Not checked: receipts, grant consumption, no broadcast (needs the full send flow).
Source: written from issue text. Uses a fake in-process Web3-shaped client (no network); if the
optional web3/eth_abi packages are absent, minimal import stubs is registered so the real
openminion preparation code runs.
"""
import sys
import traceback


def _crash(t, v, tb):  # crash = could not run (exit 3), never a false BUG
    traceback.print_exception(t, v, tb)
    sys.stdout.flush()
    sys.stderr.flush()
    import os as _os
    _os._exit(3)


sys.excepthook = _crash

import types

try:
    import web3.exceptions  # noqa: F401
except ImportError:
    w3 = types.ModuleType("web3")
    exc_mod = types.ModuleType("web3.exceptions")
    exc_mod.Web3Exception = type("Web3Exception", (Exception,), {})
    exc_mod.ContractLogicError = type("ContractLogicError", (exc_mod.Web3Exception,), {})
    w3.exceptions = exc_mod
    w3.Web3 = type("Web3", (), {})
    w3.HTTPProvider = type("HTTPProvider", (), {})
    sys.modules["web3"] = w3
    sys.modules["web3.exceptions"] = exc_mod
try:
    import eth_abi.exceptions  # noqa: F401
except ImportError:
    ea = types.ModuleType("eth_abi")
    ea_exc = types.ModuleType("eth_abi.exceptions")
    ea_exc.DecodingError = type("DecodingError", (Exception,), {})
    ea.exceptions = ea_exc
    sys.modules["eth_abi"] = ea
    sys.modules["eth_abi.exceptions"] = ea_exc

from openminion.tools.blockchain import runtime as bc

SENDER = "0x" + "11" * 20
RECIPIENT = "0x" + "22" * 20


class FakeEth:
    chain_id = 1
    gas_price = 1
    max_priority_fee = 1

    def __init__(self, nonce):
        self._nonce = nonce

    def get_transaction_count(self, sender, block):
        return self._nonce

    def estimate_gas(self, tx):
        return 21000

    def get_block(self, which):
        return {"baseFeePerGas": None}


class FakeClient:
    def __init__(self, nonce):
        self.eth = FakeEth(nonce)

    @staticmethod
    def to_checksum_address(addr):
        return addr


request = types.SimpleNamespace(kind="native_transfer", to_address=RECIPIENT, value_wei=0)
account = types.SimpleNamespace(address=SENDER)


def classify(fn):
    try:
        return fn()
    except bc._RpcFailure as exc:
        return f"rejected chain_read" if exc.operation == "chain_read" else f"rpc {exc.operation}"
    except Exception as exc:  # recorded, never counted as a rejection
        return f"error {type(exc).__name__}: {str(exc)[:60]}"


def prepare(nonce):
    def go():
        return f"prepared nonce={bc._build_prepared_transaction(request, FakeClient(nonce), account, 1)[0]['nonce']}"
    return classify(go)


control = prepare(9)
if control != "prepared nonce=9":
    print(f"unexpected control: {control}")
    sys.exit(3)
tx = bc._build_prepared_transaction(request, FakeClient(9), account, 1)[0]
send_tx = dict(tx, nonce=1)
config = types.SimpleNamespace(chain_id=1, max_total_fee_wei=10 ** 30)


def send_check(nonce, transaction):
    def go():
        client = FakeClient(nonce)
        client.eth.call = lambda *a, **k: b""
        _rpc_tx, stale = bc._validate_send_state(client, config, transaction, None, SENDER)
        return "nonce stale" if "nonce" in stale else "accepted"
    return classify(go)


send_control = send_check(9, tx)
if send_control != "accepted":
    print(f"unexpected send-check control: {send_control}")
    sys.exit(3)
seen = {f"prepare {k}": prepare(v) for k, v in (("true", True), ("1.75", 1.75), ("None", None), ("-1", -1))}
seen["send true vs nonce 1"] = send_check(True, send_tx)
seen["send 1.75 vs nonce 1"] = send_check(1.75, send_tx)
accepted = {k: v for k, v in seen.items() if v.startswith("prepared") or v == "accepted"}
if accepted:
    print(f"BUG: malformed nonce accepted {accepted} | all {seen}"[:400])
    sys.exit(1)
if all(v == "rejected chain_read" for v in seen.values()):
    print(f"FIXED: all 6 malformed nonces -> _RpcFailure(chain_read); controls ok")
    sys.exit(0)
print(f"unexpected: {seen}")
sys.exit(3)
