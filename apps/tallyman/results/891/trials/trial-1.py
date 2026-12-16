import dataclasses, importlib, inspect, json, os, subprocess, sys

def rep(cid, claim, ok, observed, bug=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300], "bug_specific": bool(bug), "scope": scope,
    }, ensure_ascii=False), flush=True)

def cli(*args, timeout=180):
    try:
        p = subprocess.run([sys.executable, "-m", "openminion", *args], capture_output=True,
                           text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return -1, "EXC " + repr(e)

def chunks(text, n=2, size=280):
    if text is None:
        return ["<none>"]
    return [text[i * size:(i + 1) * size] for i in range(n)]

def src(obj, n=2, size=280):
    try:
        return chunks(inspect.getsource(obj), n, size)
    except Exception as e:
        return ["ERR " + repr(e)]

# --- CLI surface ---
try:
    rc, out = cli("sessions", "timeline", "--help")
    rep("d1", "discovery: sessions timeline --help output", True, f"rc={rc} " + out.replace("\n", " | ")[:250], bug=True)
except Exception as e:
    rep("d1", "discovery: sessions timeline --help output", False, repr(e))

try:
    rc, out = cli("session", "timeline", "--help")
    rep("d2", "discovery: session alias timeline --help output", True, f"rc={rc} " + out.replace("\n", " | ")[:250])
except Exception as e:
    rep("d2", "discovery: session alias timeline --help output", False, repr(e))

try:
    rc, out = cli("--help")
    rep("d3", "discovery: top-level openminion --help commands", True, f"rc={rc} " + out.replace("\n", " | ")[:250])
except Exception as e:
    rep("d3", "discovery: top-level openminion --help commands", False, repr(e))

try:
    rc, out = cli("debug", "timeline", "--help")
    rep("d4", "discovery: debug timeline --help output", True, f"rc={rc} " + out.replace("\n", " | ")[:250])
except Exception as e:
    rep("d4", "discovery: debug timeline --help output", False, repr(e))

# --- presentation module ---
try:
    m = importlib.import_module("openminion.cli.presentation.session_timeline")
    names = sorted(n for n in dir(m) if not n.startswith("__"))
    rep("d5", "discovery: session_timeline module public names", True, names)
except Exception as e:
    m = None
    rep("d5", "discovery: session_timeline module public names", False, repr(e))

if m is not None:
    try:
        text = open(m.__file__, encoding="utf-8", errors="replace").read()
        for i, c in enumerate(chunks(text, 12, 280), 1):
            rep(f"d6_{i}", f"discovery: session_timeline source chunk {i}", True, c)
    except Exception as e:
        rep("d6_1", "discovery: session_timeline source chunks", False, repr(e))

try:
    from openminion.modules.storage.runtime import session_store as ss
    rep("d7", "discovery: session_store module public names", True, sorted(n for n in dir(ss) if not n.startswith("__")))
except Exception as e:
    ss = None
    rep("d7", "discovery: session_store module public names", False, repr(e))

if ss is not None:
    for nm in ("EventRecord", "MessageRecord"):
        try:
            cls = getattr(ss, nm)
            info = []
            for f in dataclasses.fields(cls):
                info.append(f"{f.name}:{f.type}")
            rep(f"d8_{nm}", f"discovery: {nm} dataclass fields", True, " ; ".join(info))
        except Exception as e:
            rep(f"d8_{nm}", f"discovery: {nm} dataclass fields", False, repr(e))
    for nm in sorted(n for n in dir(ss) if not n.startswith("_") and inspect.isclass(getattr(ss, n))):
        try:
            cls = getattr(ss, nm)
            rep(f"d9_{nm}", f"discovery: session_store class {nm} methods", True,
                sorted(n for n in dir(cls) if not n.startswith("__"))[:250])
        except Exception as e:
            rep(f"d9_{nm}", f"discovery: session_store class {nm} methods", False, repr(e))

try:
    from openminion.cli.presentation.slash_commands import terminal_slash_commands
    v = terminal_slash_commands()
    rep("d10", "discovery: terminal_slash_commands() value", True, type(v).__name__ + " " + repr(v)[:230])
except Exception as e:
    rep("d10", "discovery: terminal_slash_commands() value", False, repr(e))

try:
    from openminion.cli.interactive.terminal.shell.slash_output import PROMPT_SAFE_OUTPUT_SLASHES
    rep("d11", "discovery: PROMPT_SAFE_OUTPUT_SLASHES value", True, type(PROMPT_SAFE_OUTPUT_SLASHES).__name__ + " " + repr(PROMPT_SAFE_OUTPUT_SLASHES)[:220])
except Exception as e:
    rep("d11", "discovery: PROMPT_SAFE_OUTPUT_SLASHES value", False, repr(e))

try:
    from openminion.cli.interactive.terminal import shell as shell_mod
    fn = getattr(shell_mod, "_handle_slash", None)
    rep("d12", "discovery: _handle_slash signature", fn is not None,
        str(inspect.signature(fn))[:250] if fn else "missing")
    if fn is not None:
        for i, c in enumerate(src(fn, 6, 280), 1):
            rep(f"d13_{i}", f"discovery: _handle_slash source chunk {i}", True, c)
        try:
            text = open(shell_mod.__file__, encoding="utf-8", errors="replace").read()
            idx = [i for i, line in enumerate(text.splitlines()) if "timeline" in line.lower()]
            rep("d14", "discovery: shell source lines mentioning timeline", True, str(idx)[:250])
            if idx:
                lo = max(0, idx[0] - 5)
                rep("d15", "discovery: shell source context around timeline", True,
                    "\n".join(text.splitlines()[lo:lo + 14])[:280])
        except Exception as e:
            rep("d14", "discovery: shell source lines mentioning timeline", False, repr(e))
except Exception as e:
    rep("d12", "discovery: _handle_slash signature", False, repr(e))

try:
    from openminion.cli.commands import sessions as scm
    rep("d16", "discovery: cli.commands.sessions public names", True,
        sorted(n for n in dir(scm) if not n.startswith("__"))[:250])
    for i, c in enumerate(src(scm.run_sessions_timeline, 4, 280), 1):
        rep(f"d17_{i}", f"discovery: run_sessions_timeline source chunk {i}", True, c)
    lsp = getattr(scm, "_load_session_storage", None)
    if lsp is not None:
        for i, c in enumerate(src(lsp, 3, 280), 1):
            rep(f"d18_{i}", f"discovery: _load_session_storage source chunk {i}", True, c)
except Exception as e:
    rep("d16", "discovery: cli.commands.sessions public names", False, repr(e))

try:
    import openminion
    rep("d19", "discovery: openminion version and Agent signature", True,
        getattr(openminion, "__version__", "?") + " " + str(inspect.signature(openminion.Agent))[:200])
    rep("d20", "discovery: openminion.Agent public methods", True,
        sorted(n for n in dir(openminion.Agent) if not n.startswith("_"))[:250])
except Exception as e:
    rep("d19", "discovery: openminion version and Agent signature", False, repr(e))

try:
    from openminion.api import APIRuntime
    rep("d21", "discovery: APIRuntime public methods", True,
        sorted(n for n in dir(APIRuntime) if not n.startswith("_"))[:250])
except Exception as e:
    rep("d21", "discovery: APIRuntime public methods", False, repr(e))

print("DONE")
