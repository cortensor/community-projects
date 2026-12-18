import importlib, inspect, json, sys, types


def emit(cid, claim, fn):
    try:
        ok, observed = True, fn()
    except Exception as exc:
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": " ".join(str(observed).split())[:300],
                                 "bug_specific": False, "scope": "here"}, ensure_ascii=False))


def _generic(name):
    def f(*a, **k):
        return b""
    f.__name__ = name
    return f


def _stub():
    made = []
    try:
        import web3  # noqa: F401
    except Exception:
        web3 = types.ModuleType("web3")
        exc_mod = types.ModuleType("web3.exceptions")

        class Web3Exception(Exception):
            pass

        class Web3RPCError(Web3Exception):
            pass

        class BlockNotFound(Web3Exception):
            pass

        exc_mod.Web3Exception = Web3Exception
        exc_mod.Web3RPCError = Web3RPCError
        exc_mod.BlockNotFound = BlockNotFound
        providers = types.ModuleType("web3.providers")
        base = types.ModuleType("web3.providers.base")

        class JSONBaseProvider:
            def __init__(self, *a, **k):
                pass

            def make_request(self, method, params):
                raise NotImplementedError(method)

        class HTTPProvider(JSONBaseProvider):
            def __init__(self, endpoint_uri=None, **k):
                self.endpoint_uri = endpoint_uri

        base.JSONBaseProvider = JSONBaseProvider
        base.HTTPProvider = HTTPProvider
        providers.base = base

        class Web3:
            def __init__(self, provider=None, **k):
                self.provider = provider

            @staticmethod
            def to_checksum_address(address):
                return address

            @staticmethod
            def to_hex(primitive=None, hexstr=None, text=None):
                return hexstr if hexstr is not None else "0x"

            @staticmethod
            def is_address(address):
                return True

        web3.Web3 = Web3
        web3.HTTPProvider = HTTPProvider
        web3.Web3Exception = Web3Exception
        web3.exceptions = exc_mod
        web3.providers = providers
        web3.contract = types.ModuleType("web3.contract")
        sys.modules["web3"] = web3
        sys.modules["web3.exceptions"] = exc_mod
        sys.modules["web3.providers"] = providers
        sys.modules["web3.providers.base"] = base
        sys.modules["web3.contract"] = web3.contract
        made.append("web3")
    for mod in ("eth_abi", "eth_utils", "eth_typing", "eth_keys"):
        try:
            importlib.import_module(mod)
        except Exception:
            m = types.ModuleType(mod)
            m.__getattr__ = _generic
            sys.modules[mod] = m
            made.append(mod)
    try:
        import eth_account  # noqa: F401
    except Exception:
        ea = types.ModuleType("eth_account")

        class _Acct:
            address = "0x" + "11" * 20

            def sign_transaction(self, transaction):
                class Signed:
                    rawTransaction = b"\x01"
                    raw_transaction = b"\x01"
                    hash = b"\x02"
                return Signed()

        class Account:
            @classmethod
            def from_key(cls, key):
                return _Acct()

        ea.Account = Account
        ea.__getattr__ = _generic
        sys.modules["eth_account"] = ea
        made.append("eth_account")
    return ",".join(made) or "none"


emit("s0", "stub optional blockchain deps for import", lambda: _stub())

rt = importlib.import_module("openminion.tools.blockchain.runtime")
cfgm = importlib.import_module("openminion.tools.blockchain.config")
schemas = importlib.import_module("openminion.tools.blockchain.schemas")


def comp(obj):
    try:
        src = inspect.getsource(obj)
    except Exception as exc:
        return f"ERR {type(exc).__name__}: {exc}"
    parts = []
    for line in src.splitlines():
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        parts.append(t)
    return " ".join(parts)


def emit_src(prefix, obj, label, limit=8):
    text = comp(obj)
    n = min(limit, max(1, (len(text) + 279) // 280))
    for i in range(n):
        emit(f"{prefix}{i}", f"source of {label} chunk {i}",
             lambda i=i, text=text: text[i * 280:(i + 1) * 280])


def fields(obj):
    try:
        mf = obj.model_fields
    except Exception:
        mf = getattr(obj, "__fields__", {})
    out = []
    for name, f in mf.items():
        ann = getattr(f, "annotation", None)
        try:
            req = f.is_required()
        except Exception:
            req = True
        out.append(f"{name}{'' if req else '?'}:{getattr(ann, '__name__', str(ann))[:20]}")
    return "; ".join(out)


emit_src("prep_", rt.prepare_transaction, "prepare_transaction", 7)
emit("f_ctx", "CallContext fields", lambda: fields(schemas.CallContext))
emit("f_env", "EnvironmentConfig fields",
     lambda: fields(importlib.import_module("openminion.base.config.env").EnvironmentConfig))
emit_src("cfg_", cfgm.resolve_blockchain_config, "resolve_blockchain_config", 5)
emit("f_ad", "PREPARE_REQUEST_ADAPTER fields", lambda: fields(schemas.PREPARE_REQUEST_ADAPTER))
emit("n_rt", "runtime module public names",
     lambda: ", ".join(sorted(n for n in dir(rt) if not n.startswith("__"))))
print("DONE")
