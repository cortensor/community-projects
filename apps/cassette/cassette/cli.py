"""Command line: cassette record / replay / compare / diff."""

from __future__ import annotations

import argparse
import hashlib
import re
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .proxy import start_record, start_replay, write_agent_config
from .store import Cassette, request_key

CASSETTE_FILE = "cassette.jsonl"
META_FILE = "meta.json"
STDOUT_FILE = "stdout.txt"


def _prepare(path: Path, *, fresh: bool = False) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    if fresh and (path / CASSETTE_FILE).exists():
        (path / CASSETTE_FILE).unlink()
    return path


def _run_child(cmd: list[str], env: dict[str, str]) -> tuple[int, str, float]:
    started = time.time()
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    elapsed = time.time() - started
    output = (proc.stdout or "") + (proc.stderr or "")
    print(output, end="")
    return proc.returncode, output, elapsed


def _child_env(run_dir: Path, base_url: str) -> dict[str, str]:
    home = run_dir / "home"
    config = write_agent_config(
        home / ".openminion" / "agents.json",
        base_url=base_url,
        model=os.environ.get("CASSETTE_MODEL", "qwen05:latest"),
    )
    env = dict(os.environ)
    env["OPENMINION_HOME"] = str(home)
    env["OPENMINION_CONFIG_PATH"] = str(config)
    env["CASSETTE_MODE"] = "1"
    return env


def _report(run_dir: Path, *, mode: str, code: int, output: str, elapsed: float, calls: int, misses: list, entries: int, timeline: list | None = None) -> None:
    digest = hashlib.sha256(output.encode("utf-8")).hexdigest()
    meta = {
        "mode": mode,
        "exit_code": code,
        "chat_calls": calls,
        "cassette_entries": entries,
        "misses": len(misses),
        "stdout_sha256": digest,
        "seconds": round(elapsed, 3),
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if timeline:
        meta["timeline"] = [
            {"event": e.get("event"), "at": round(e.get("start") or e.get("end"), 3)} for e in timeline
        ]
    (run_dir / META_FILE).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (run_dir / STDOUT_FILE).write_text(output, encoding="utf-8")
    print(
        f"\n[{mode}] exit={code} model_calls={calls} recorded={entries} "
        f"misses={len(misses)} seconds={elapsed:.2f} output_sha256={digest[:16]}"
    )


def cmd_record(args: argparse.Namespace) -> int:
    run_dir = _prepare(Path(args.dir), fresh=not args.append)
    cassette = Cassette.open(run_dir / CASSETTE_FILE)
    proxy = start_record(cassette, upstream=args.upstream)
    env = _child_env(run_dir, proxy.url)
    try:
        code, output, elapsed = _run_child(args.cmd, env)
    finally:
        proxy.stop()
    _report(run_dir, mode="record", code=code, output=output, elapsed=elapsed,
            calls=proxy.chat_calls, misses=proxy.misses, entries=len(cassette),
            timeline=getattr(proxy, "timeline", []))
    return code


def cmd_replay(args: argparse.Namespace) -> int:
    src = Path(args.dir)
    cassette = Cassette.open(src / CASSETTE_FILE)
    if len(cassette) == 0:
        print(f"cassette is empty: {src / CASSETTE_FILE}", file=sys.stderr)
        return 2
    out_dir = _prepare(Path(args.out) if args.out else src / "replay", fresh=False)
    proxy = start_replay(cassette, strict=args.strict)
    env = _child_env(out_dir, proxy.url)
    try:
        code, output, elapsed = _run_child(args.cmd, env)
    finally:
        proxy.stop()
    hard = [m for m in proxy.misses if m.get("kind") == "miss"]
    drift = [m for m in proxy.misses if m.get("kind") == "drift"]
    for miss in proxy.misses:
        print(f"  cassette {miss['kind']}: {miss['detail']}")
    if hard:
        code = code or 3
    _report(out_dir, mode="replay", code=code, output=output, elapsed=elapsed,
            calls=proxy.chat_calls, misses=proxy.misses, entries=len(cassette))
    return code


def _meta(run_dir: Path) -> dict:
    meta_path = run_dir / META_FILE
    return json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}


def cmd_compare(args: argparse.Namespace) -> int:
    a, b = Path(args.a), Path(args.b)
    ma, mb = _meta(a), _meta(b)
    same_output = ma.get("stdout_sha256") == mb.get("stdout_sha256")
    ca, cb = Cassette.open(a / CASSETTE_FILE), Cassette.open(b / CASSETTE_FILE)
    print(f"A: {a}  mode={ma.get('mode')} calls={ma.get('chat_calls')} "
          f"seconds={ma.get('seconds')} sha={str(ma.get('stdout_sha256'))[:16]}")
    print(f"B: {b}  mode={mb.get('mode')} calls={mb.get('chat_calls')} "
          f"seconds={mb.get('seconds')} sha={str(mb.get('stdout_sha256'))[:16]}")
    print(f"identical output: {'yes' if same_output else 'NO'}")
    speed = 0.0
    if ma.get("seconds") and mb.get("seconds"):
        speed = float(ma["seconds"]) / max(float(mb["seconds"]), 0.001)
    print(f"replay speedup: {speed:.1f}x")
    print(f"requests: A={len(ca)} B={len(cb)}")
    if not same_output and (a / STDOUT_FILE).exists() and (b / STDOUT_FILE).exists():
        for line in _first_diff((a / STDOUT_FILE).read_text(encoding="utf-8").splitlines(),
                                (b / STDOUT_FILE).read_text(encoding="utf-8").splitlines()):
            print(line)
    return 0 if same_output else 1


def _first_diff(a: list[str], b: list[str]):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            yield f"  first differing line {i + 1}:\n    A: {x}\n    B: {y}"
            return
    if len(a) != len(b):
        longer = "A" if len(a) > len(b) else "B"
        yield f"  {longer} has {abs(len(a) - len(b))} more line(s)"


def cmd_diff(args: argparse.Namespace) -> int:
    a, b = Path(args.a), Path(args.b)
    ca, cb = Cassette.open(a / CASSETTE_FILE), Cassette.open(b / CASSETTE_FILE)
    ka = {e.key: e for e in ca.entries}
    kb = {e.key: e for e in cb.entries}
    only_a, only_b = ka.keys() - kb.keys(), kb.keys() - ka.keys()
    shared = ka.keys() & kb.keys()
    print(f"# cassette diff\nA: {a} ({len(ca)} requests)\nB: {b} ({len(cb)} requests)\n")
    print(f"shared requests   : {len(shared)}")
    print(f"only in A         : {len(only_a)}")
    print(f"only in B         : {len(only_b)}")
    if shared:
        changed = []
        for key in shared:
            ta = _tool_names(ka[key])
            tb = _tool_names(kb[key])
            if ta != tb:
                changed.append((key, ta, tb))
        print(f"shared but model called different tools: {len(changed)}")
        for key, ta, tb in changed[:5]:
            print(f"  - A tools {ta} -> B tools {tb}")
    for key in list(only_b)[:5]:
        entry = kb[key]
        msgs = (entry.request or {}).get("messages") or []
        last = msgs[-1] if msgs else {}
        print(f"\nnew request in B (message[{len(msgs) - 1}] {last.get('role', '?')}):")
        text = " ".join(str(last.get("content", "")).split())
        print(f"  {text[:240]}{'…' if len(text) > 240 else ''}")
    drift = bool(only_a or only_b)
    return 1 if drift else 0


def _tool_names(entry) -> list[str]:
    return [name for name, _args in _calls(entry)]


def _calls(entry) -> list[tuple[str, str]]:
    """Tool calls, whether the provider returned them natively or as JSON text."""
    message = (entry.response or {}).get("message") or {}
    calls = [(c.get("function", {}).get("name", "?"), c.get("function", {}).get("arguments", ""))
             for c in (message.get("tool_calls") or [])]
    if calls:
        return calls
    text = (message.get("content") or "").strip()
    for candidate in re.findall(r"<tool_call>(.*?)</tool_call>", text, re.S):
        try:
            data = json.loads(candidate)
            calls.append((data.get("name", "?"), json.dumps(data.get("arguments", {}))))
        except json.JSONDecodeError:
            continue
    if not calls and text.startswith("{"):
        # The fallback tool strategy can concatenate several JSON envelopes in one reply.
        decoder = json.JSONDecoder()
        index = 0
        while index < len(text):
            try:
                data, offset = decoder.raw_decode(text, index)
            except json.JSONDecodeError:
                break
            index = offset
            if isinstance(data, dict):
                for call in data.get("tool_calls") or []:
                    calls.append((call.get("name", "?"), json.dumps(call.get("arguments", {}))))
            while index < len(text) and text[index] in " \n\t":
                index += 1
    return calls


def cmd_inspect(args: argparse.Namespace) -> int:
    cassette = Cassette.open(Path(args.dir) / CASSETTE_FILE)
    for entry in cassette.entries:
        calls = _calls(entry)
        summary = ", ".join(f"{name}({_short(args)})" for name, args in calls) or "text answer"
        print(f"[{entry.seq}] {entry.key[:12]} messages={len((entry.request or {}).get('messages') or [])} -> {summary}")
    return 0


def _short(value) -> str:
    text = " ".join(str(value).split())
    return text[:80] + ("…" if len(text) > 80 else "")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cassette", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record", help="run a command and record its model traffic")
    rec.add_argument("--dir", required=True, help="run directory")
    rec.add_argument("--upstream", default="http://127.0.0.1:11434")
    rec.add_argument("--append", action="store_true", help="keep an existing cassette")
    rec.add_argument("cmd", nargs=argparse.REMAINDER)
    rec.set_defaults(func=cmd_record)

    rep = sub.add_parser("replay", help="run a command against a recorded cassette")
    rep.add_argument("--dir", required=True)
    rep.add_argument("--out", help="directory for replay artefacts (default: <dir>/replay)")
    rep.add_argument("--strict", action="store_true",
                     help="fail on prompt drift instead of serving the recording with a warning")
    rep.add_argument("cmd", nargs=argparse.REMAINDER)
    rep.set_defaults(func=cmd_replay)

    cmp_p = sub.add_parser("compare", help="compare two runs' outputs")
    cmp_p.add_argument("a")
    cmp_p.add_argument("b")
    cmp_p.set_defaults(func=cmd_compare)

    dif = sub.add_parser("diff", help="compare two cassettes")
    dif.add_argument("a")
    dif.add_argument("b")
    dif.set_defaults(func=cmd_diff)

    ins = sub.add_parser("inspect", help="print what the agent did per request")
    ins.add_argument("dir")
    ins.set_defaults(func=cmd_inspect)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "cmd", None):
        if args.cmd and args.cmd[0] == "--":
            args.cmd = args.cmd[1:]
        if not args.cmd:
            print("no command given after --", file=sys.stderr)
            return 2
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
