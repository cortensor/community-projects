import importlib, inspect, json, os, re, sys, types


def emit(cid, claim, fn):
    try:
        ok, observed = True, fn()
    except Exception as exc:
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": " ".join(str(observed).split())[:290],
                                 "bug_specific": False, "scope": "here"}, ensure_ascii=False))


def _gen(name):
    def f(*a, **k):
        return b""
    f.__name__ = name
    return f


def stubs():
    made = []
    try:
        import web3  # noqa
    except Exception:
        w = types.ModuleType("web3")
        ex = types.ModuleType("web3.exceptions")

        class Web3Exception(Exception):
            pass

        class Web3RPCError(Web3Exception):
            pass

        ex.Web3Exception = Web3Exception
        ex.Web3RPCError = Web3RPCError
        ex.BlockNotFound = Web3Exception
        pv = types.ModuleType("web3.providers")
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
        pv.base = base

        class Web3:
            def __init__(self, provider=None, **k):
                self.provider = provider

            @staticmethod
            def to_checksum_address(a):
                return a

            @staticmethod
            def to_hex(primitive=None, hexstr=None, text=None):
                return hexstr or "0x"

            @staticmethod
            def is_address(a):
                return True

        w.Web3 = Web3
        w.HTTPProvider = HTTPProvider
        w.Web3Exception = Web3Exception
        w.exceptions = ex
        w.providers = pv
        w.contract = types.ModuleType("web3.contract")
        sys.modules.update({"web3": w, "web3.exceptions": ex, "web3.providers": pv,
                            "web3.providers.base": base, "web3.contract": w.contract})
        made.append("web3")
    for mod in ("eth_abi", "eth_utils", "eth_typing"):
        try:
            importlib.import_module(mod)
        except Exception:
            m = types.ModuleType(mod)
            m.__getattr__ = _gen
            sys.modules[mod] = m
            made.append(mod)
    try:
        import eth_account  # noqa
    except Exception:
        ea = types.ModuleType("eth_account")

        class Account:
            @classmethod
            def from_key(cls, key):
                raise RuntimeError("stub")

        ea.Account = Account
        ea.__getattr__ = _gen
        sys.modules["eth_account"] = ea
        made.append("eth_account")
    return ",".join(made) or "none"


emit("s0", "stub optional blockchain deps", stubs)

rt = importlib.import_module("openminion.tools.blockchain.runtime")


class FE:
    def __init__(self, v):
        self.v = v

    def get_transaction_count(self, a, b=None):
        return self.v


class FW:
    def __init__(self, v):
        self.eth = FE(v)


def d1():
    fn = getattr(rt, "_pending_nonce", None)
    if fn is None:
        return "ABSENT(no _pending_nonce helper)"
    out = []
    for lab, v in (("9", 9), ("0", 0), ("0x9", "0x9"), ("0x0", "0x0"), ("0x1", "0x1"),
                   ("T", True), ("F", False), ("1.75", 1.75), ("None", None), ("-1", -1),
                   ("abc", "abc"), ("'9'", "9")):
        try:
            out.append(f"{lab}->{fn(FW(v), '0x' + '11' * 20)!r}")
        except Exception as exc:
            out.append(f"{lab}->{type(exc).__name__}")
    return " ".join(out)


emit("d1", "nonce helper accepts supported values and rejects malformed ones", d1)


def d2():
    import ast
    src = inspect.getsource(rt._build_prepared_transaction)
    tree = ast.parse(src.strip())
    uses = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in ("client", "account", "request", "web3"):
            uses.add(f"{node.value.id}.{node.attr}")
    calls = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            calls.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "?"))
    return f"uses={sorted(uses)} calls={sorted(calls)}"


emit("d2", "prepared transaction builder client usage", d2)


def d3():
    src = inspect.getsource(rt.resolve_blockchain_config)
    return " ".join(src.split())[:290]


emit("d3", "blockchain config resolution source", d3)


def d4():
    path = inspect.getsourcefile(rt)
    text = open(path, encoding="utf-8").read()
    codes = sorted(set(re.findall(r'"([A-Z][A-Z_]{3,})"', text)))
    return ",".join(codes)


emit("d4", "structured result codes in runtime module", d4)


def d5():
    src = inspect.getsource(rt._error)
    return " ".join(src.split())[:290]


emit("d5", "structured error helper source", d5)


def d6():
    return ", ".join(sorted(n for n in dir(rt) if not n.startswith("__")))


emit("d6", "runtime module public names", d6)


def d7():
    import openminion.tools.blockchain.schemas as sch
    mf = getattr(sch.PREPARE_REQUEST_ADAPTER, "model_fields", {})
    return "; ".join(f"{k}:{getattr(v, 'annotation', None)}" for k, v in mf.items())[:290]


emit("d7", "prepare request adapter fields", d7)


def d8():
    import openminion
    root = os.path.dirname(os.path.dirname(openminion.__file__))
    names = set()
    for dirpath, _d, files in os.walk(root):
        for f in files:
            if f.endswith(".py"):
                try:
                    text = open(os.path.join(dirpath, f), encoding="utf-8").read()
                except Exception:
                    continue
                for m in re.findall(r'OPENMINION_[A-Z0-9_]+', text):
                    if any(k in m for k in ("BLOCKCHAIN", "RPC", "CHAIN", "WEB3")):
                        names.add(m)
    return ",".join(sorted(names))[:290]


emit("d8", "blockchain related environment variable names", d8)


def d9():
    return " ".join(inspect.getsource(rt.prepare_transaction).split())[:290]


emit("d9", "prepare_transaction source head", d9)
print("DONE")
