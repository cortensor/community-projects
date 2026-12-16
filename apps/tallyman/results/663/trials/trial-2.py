import importlib, inspect, json, sys, types

rt = importlib.import_module("openminion.tools.blockchain.runtime")
prep = importlib.import_module("openminion.tools.blockchain.preparations")


def emit(cid, claim, fn):
    try:
        ok, observed = True, fn()
    except Exception as exc:
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": " ".join(str(observed).split())[:290],
                                 "bug_specific": False, "scope": "here"}, ensure_ascii=False))


class FakeEth:
    def __init__(self, value):
        self.value = value

    def get_transaction_count(self, address, block=None):
        return self.value


class FakeW3:
    def __init__(self, value):
        self.eth = FakeEth(value)


def probe_helper():
    fn = getattr(rt, "_pending_nonce", None)
    if fn is None:
        raise AttributeError("no _pending_nonce in runtime")
    out = []
    for label, value in (("int9", 9), ("int0", 0), ("hex9", "0x9"), ("hex0", "0x0"),
                         ("true", True), ("false", False), ("float", 1.75),
                         ("null", None), ("neg", -1), ("str", "abc")):
        try:
            out.append(f"{label}={fn(FakeW3(value), '0x' + '11' * 20)!r}")
        except Exception as exc:
            out.append(f"{label}={type(exc).__name__}")
    return " ".join(out)


emit("q1", "fixed nonce helper accepts supported values and rejects malformed ones", probe_helper)


def prep_calls():
    import ast
    tree = ast.parse(inspect.getsource(rt.prepare_transaction).strip())
    fn = tree.body[0]
    calls, strs = set(), []
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            calls.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "?"))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value not in strs:
            strs.append(node.value)
    return f"calls={sorted(calls)} strs={strs[:8]}"


emit("q2", "prepare_transaction call flow and result codes", prep_calls)


def build_calls():
    import ast
    tree = ast.parse(inspect.getsource(rt._build_prepared_transaction).strip())
    fn = tree.body[0]
    calls, attrs = set(), set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            calls.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "?"))
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id in ("client", "account", "request", "web3"):
                attrs.add(f"{node.value.id}.{node.attr}")
    return f"calls={sorted(calls)} attrs={sorted(attrs)}"


emit("q3", "prepared transaction builder client calls", build_calls)


def names(mod, keywords, limit):
    out = []
    for n in sorted(dir(mod)):
        if any(k in n.lower() for k in keywords):
            o = getattr(mod, n, None)
            if callable(o):
                try:
                    out.append(f"{n}{inspect.signature(o)}")
                except Exception:
                    out.append(n)
            else:
                out.append(n)
    return "; ".join(out)[:limit]


emit("q4", "runtime send/grant entry points", lambda: names(rt, ("send", "sign", "grant", "receipt", "nonce", "author"), 210))
emit("q5", "preparations session/grant entry points", lambda: names(prep, ("resolve", "grant", "receipt", "session", "prepare", "consume"), 210))
print("DONE")
