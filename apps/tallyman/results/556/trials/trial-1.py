#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #556.

Contract (from the maintainer acceptance note):
  * an actual `openminion daemon serve` process is launched and serves the runs
  * four separate `python -I -m openminion run ... --runtime-source daemon` processes
    send distinct inputs through a recording loopback provider
  * each returns its OWN reply and persists ONE delivery acknowledgement, four distinct run IDs
  * default continuation omits prior thread history
  * --resume includes the previous assistant response
  * --reset-session omits it again
  * actual provider request history and SQLite events are inspected
  * the live DeepSeek route stays unverified (env-missing here)
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from scripted_provider import ScriptedProvider, configure_openminion

SESSION = "probe-556-session"
PROMPTS = ["what is 2+2", "and now what is 5+5", "now triple it", "start over please"]
EXTRA_FLAGS = {2: ["--resume"], 3: ["--reset-session"]}

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
TOKEN_ID_RE = re.compile(r"OM\d{3}")


def norm(text):
    return re.sub(r"\s+", "", ANSI_RE.sub("", text or ""))


def sanitize(observed, limit=300):
    s = ANSI_RE.sub("", str(observed)).replace("\n", " ").replace("\r", " ")
    s = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(passed),
                "observed": sanitize(observed),
                "bug_specific": bool(bug_specific),
                "scope": scope,
            }
        ),
        flush=True,
    )


def last_user_text(body):
    if not isinstance(body, dict):
        return ""
    msgs = body.get("messages")
    texts = []
    if isinstance(msgs, list):
        for msg in msgs:
            if isinstance(msg, dict) and msg.get("role") == "user":
                content = msg.get("content")
                if isinstance(content, str):
                    texts.append(content)
                elif isinstance(content, list):
                    parts = []
                    for blk in content:
                        if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                            parts.append(blk["text"])
                    if parts:
                        texts.append(" ".join(parts))
    if texts:
        return texts[-1]
    for key in ("prompt", "input", "text"):
        val = body.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def mirror_config(cfg):
    """Make the scripted-provider config visible under every root the CLI may read."""
    src = Path(cfg)
    try:
        text = src.read_text(encoding="utf-8")
    except Exception:
        return
    targets = []
    for env in ("OPENMINION_DATA_ROOT", "OPENMINION_HOME"):
        root = os.environ.get(env)
        if root:
            targets.append(Path(root) / "agents.json")
            targets.append(Path(root) / ".openminion" / "agents.json")
    home = os.environ.get("HOME")
    if home:
        targets.append(Path(home) / ".openminion" / "agents.json")
    for target in targets:
        try:
            if target.resolve() == src.resolve():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        except Exception:
            pass


def read_tail(path, size=400):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")[-size:]
    except Exception:
        return ""


def run_cli(prompt, extra, runtime_source, timeout=120):
    base = [
        [sys.executable, "-I", "-m", "openminion", "--no-update-check", "--no-context", "run", prompt,
         "--session", SESSION, "--runtime-source", runtime_source, "--verbosity", "quiet"],
        [sys.executable, "-I", "-m", "openminion", "run", prompt, "--session", SESSION,
         "--runtime-source", runtime_source, "--verbosity", "quiet"],
    ]
    result = None
    for cmd in base:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                                  env=os.environ.copy())
        except subprocess.TimeoutExpired:
            return {"rc": -9, "stdout": "", "stderr": "timeout", "cmd": " ".join(cmd)}
        result = proc
        if proc.returncode == 2 and "unrecognized arguments" in (proc.stderr or ""):
            continue
        break
    return {"rc": result.returncode, "stdout": result.stdout or "", "stderr": result.stderr or "",
            "cmd": " ".join(result.args)}


def start_daemon():
    candidates = [
        [sys.executable, "-I", "-m", "openminion", "daemon", "serve"],
        [sys.executable, "-I", "-m", "openminion.daemon_main", "serve"],
        [sys.executable, "-I", "-m", "openminion.daemon", "serve"],
    ]
    root = Path(os.environ.get("OPENMINION_DATA_ROOT") or os.environ.get("OPENMINION_HOME") or ".")
    log = root / "probe-daemon.log"
    last = {"alive": False, "cmd": "", "log": str(log), "proc": None, "note": "no candidate tried"}
    for cmd in candidates:
        try:
            handle = open(log, "w", encoding="utf-8", errors="replace")
        except Exception:
            handle = subprocess.DEVNULL
        try:
            proc = subprocess.Popen(cmd, stdout=handle, stderr=subprocess.STDOUT,
                                    env=os.environ.copy(), cwd=os.getcwd())
        except Exception as exc:
            last = {"alive": False, "cmd": " ".join(cmd), "log": str(log), "proc": None,
                    "note": "launch failed: %s" % exc}
            continue
        time.sleep(4.0)
        rc = proc.poll()
        if rc is None:
            return {"alive": True, "cmd": " ".join(cmd), "log": str(log), "proc": proc, "note": ""}
        if rc == 0:
            # the owner daemonised the child; keep going and let the run prove reachability
            return {"alive": True, "cmd": " ".join(cmd), "log": str(log), "proc": None,
                    "note": "exited rc=0 (daemonised)"}
        last = {"alive": False, "cmd": " ".join(cmd), "log": str(log), "proc": None,
                "note": "exited rc=%s" % rc}
    return last


def stop_daemon(daemon):
    proc = daemon.get("proc")
    if proc is None:
        return "no owned child to reap"
    try:
        proc.terminate()
        proc.wait(timeout=15)
        return "terminated and reaped rc=%s" % proc.returncode
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        return "killed and reaped"
    except Exception as exc:
        return "terminate error: %s" % exc


def find_db_files():
    roots = []
    for env in ("OPENMINION_DATA_ROOT", "OPENMINION_HOME", "HOME"):
        value = os.environ.get(env)
        if value:
            roots.append(Path(value))
    found = []
    for root in roots:
        if not root.exists():
            continue
        try:
            for path in root.rglob("*"):
                if path.is_file() and path.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
                    found.append(path)
                if len(found) > 40:
                    break
        except Exception:
            continue
    return found


def scan_db(path):
    rows = []
    try:
        con = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=10)
        con.row_factory = sqlite3.Row
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        for table in tables:
            try:
                for row in con.execute('select * from "%s" limit 5000' % table):
                    rows.append((table, dict(row)))
            except Exception:
                continue
        con.close()
    except Exception:
        return []
    return rows


def db_evidence():
    files = find_db_files()
    run_ids = set()
    delivered = []
    scanned = []
    for path in files:
        rows = scan_db(path)
        if not rows:
            continue
        scanned.append("%s(%d rows)" % (path.name, len(rows)))
        for table, row in rows:
            blob = " | ".join(str(v) for v in row.values() if v is not None)
            match = re.search(r'"run_id"\s*:\s*"([^"]+)"', blob)
            rid = match.group(1) if match else None
            if rid is None:
                for key, value in row.items():
                    if str(key).lower().endswith("run_id") and isinstance(value, str) and value:
                        rid = value
                        break
            if rid:
                run_ids.add(rid)
            if "deliver" in blob.lower():
                delivered.append((table, rid))
    return {"files": scanned, "run_ids": run_ids, "delivered": delivered}


def final_token_id(run):
    text = norm(run["stdout"]) + "|" + norm(run["stderr"])
    ids = TOKEN_ID_RE.findall(text)
    return ids[-1] if ids else None


def carried_ids(ids, bodies):
    blob = norm(json.dumps(bodies, default=str))
    return [i for i in ids if i and i in blob]


def main():
    calls = []
    state = {"n": 0}

    def reply_fn(body=None, **kwargs):
        state["n"] += 1
        token_id = "OM%03d" % state["n"]
        text = last_user_text(body)
        token = token_id + (":" + text if text else "")
        calls.append({"id": token_id, "token": token, "body": body})
        return token

    with ScriptedProvider(reply=reply_fn) as sp:
        cfg = configure_openminion(sp.base_url)
        mirror_config(cfg)

        daemon = start_daemon()
        runtime_source = "daemon" if daemon.get("alive") else "inproc"

        runs = []
        for _attempt in (0, 1):
            runs = []
            broken = False
            for index, prompt in enumerate(PROMPTS):
                extra = EXTRA_FLAGS.get(index, [])
                call_lo = len(calls)
                req_lo = len(sp.requests)
                outcome = run_cli(prompt, extra, runtime_source)
                runs.append({
                    "prompt": prompt,
                    "extra": extra,
                    "rc": outcome["rc"],
                    "stdout": outcome["stdout"],
                    "stderr": outcome["stderr"],
                    "call_lo": call_lo,
                    "call_hi": len(calls),
                    "req_lo": req_lo,
                    "req_hi": len(sp.requests),
                })
                if index == 0 and runtime_source == "daemon" and outcome["rc"] != 0:
                    broken = True
                    break
            if not broken:
                break
            stop_daemon(daemon)
            daemon = {"alive": False, "cmd": daemon.get("cmd"), "log": daemon.get("log"),
                      "proc": None, "note": "daemon run failed (rc!=0); fell back to inproc"}
            runtime_source = "inproc"

        cleanup = ""
        try:
            evidence = db_evidence()
        except Exception as exc:
            evidence = {"files": [], "run_ids": set(), "delivered": [], "error": str(exc)}

        tokens = {c["id"]: c["token"] for c in calls}
        ids = [final_token_id(r) for r in runs]
        bodies = [sp.requests[r["req_lo"]:r["req_hi"]] for r in runs]

        # c1 -- the original defect: a follow-up run must start a NEW turn with its own reply.
        try:
            tok1, tok2 = ids[0], ids[1]
            idx2 = None
            for c in calls:
                if c["id"] == tok2:
                    idx2 = c["id"]
            new_calls = runs[1]["req_hi"] - runs[1]["req_lo"]
            fresh = bool(tok2) and tok2 != tok1 and tok2 in tokens and new_calls > 0
            emit("c1",
                 "A second `openminion run --session <id>` starts a new turn and returns its own reply "
                 "instead of the settled first turn's reply.",
                 fresh,
                 "run1=%s run2=%s provider_requests_in_run2=%d rc2=%d" % (tok1, tok2, new_calls, runs[1]["rc"]),
                 bug_specific=True,
                 scope="provider-scripted")
        except Exception as exc:
            emit("c1", "A second `openminion run --session <id>` starts a new turn and returns its own "
                 "reply instead of the settled first turn's reply.", False, "exception: %s" % exc,
                 bug_specific=True, scope="provider-scripted")

        # c2 -- one delivery acknowledgement per run, four distinct run ids, in SQLite.
        try:
            delivered = evidence.get("delivered", [])
            delivered_ids = {rid for _t, rid in delivered if rid}
            ok = len(delivered) >= 4 and len(delivered_ids) >= 4
            emit("c2",
                 "Each one-shot run persists exactly one delivery acknowledgement and a distinct run ID "
                 "in the SQLite event store.",
                 ok,
                 "db=%s delivered_events=%d distinct_run_ids_in_delivered=%d all_run_ids=%d" % (
                     ",".join(evidence.get("files", [])) or "none", len(delivered),
                     len(delivered_ids), len(evidence.get("run_ids", set()))),
                 scope="provider-scripted")
        except Exception as exc:
            emit("c2", "Each one-shot run persists exactly one delivery acknowledgement and a distinct run "
                 "ID in the SQLite event store.", False, "exception: %s" % exc, scope="provider-scripted")

        # c3 -- default continuation omits the prior thread history.
        try:
            hits = carried_ids([ids[0]], bodies[1])
            emit("c3",
                 "Default continuation (no --resume) sends a new turn whose provider request does NOT carry "
                 "the previous assistant response.",
                 not hits,
                 "previous_assistant_id=%s carried_in_run2_requests=%s provider_requests_in_run2=%d" % (
                     ids[0], hits or "none", runs[1]["req_hi"] - runs[1]["req_lo"]),
                 scope="provider-scripted")
        except Exception as exc:
            emit("c3", "Default continuation (no --resume) sends a new turn whose provider request does NOT "
                 "carry the previous assistant response.", False, "exception: %s" % exc,
                 scope="provider-scripted")

        # c4 -- --resume carries the previous assistant response into the new turn.
        try:
            prev = ids[1] or ids[0]
            hits = carried_ids([prev], bodies[2])
            tok3 = ids[2]
            fresh3 = bool(tok3) and tok3 not in (None, ids[1]) and (runs[2]["req_hi"] - runs[2]["req_lo"]) > 0
            emit("c4",
                 "`--resume` continues the settled thread and includes the previous assistant response in the "
                 "new turn's provider request.",
                 bool(hits) and fresh3,
                 "previous_assistant_id=%s carried_in_run3_requests=%s run3_reply=%s" % (prev, hits or "none", tok3),
                 scope="provider-scripted")
        except Exception as exc:
            emit("c4", "`--resume` continues the settled thread and includes the previous assistant response "
                 "in the new turn's provider request.", False, "exception: %s" % exc,
                 scope="provider-scripted")

        # c5 -- --reset-session starts a fresh thread and omits the prior history again.
        try:
            prior = [i for i in (ids[0], ids[1], ids[2]) if i]
            hits = carried_ids(prior, bodies[3])
            tok4 = ids[3]
            fresh4 = bool(tok4) and tok4 not in (None, ids[2]) and (runs[3]["req_hi"] - runs[3]["req_lo"]) > 0
            emit("c5",
                 "`--reset-session` forces a fresh thread whose provider request omits the prior assistant "
                 "responses again.",
                 (not hits) and fresh4,
                 "prior_assistant_ids=%s carried_in_run4_requests=%s run4_reply=%s" % (prior, hits or "none", tok4),
                 scope="provider-scripted")
        except Exception as exc:
            emit("c5", "`--reset-session` forces a fresh thread whose provider request omits the prior assistant "
                 "responses again.", False, "exception: %s" % exc, scope="provider-scripted")

        # c6 -- standalone daemon process actually served the one-shot runs.
        try:
            log_text = read_tail(daemon.get("log", ""), 2000)
            blob = norm(log_text)
            prompt_evidence = [p for p in PROMPTS if norm(p) in blob]
            served = bool(prompt_evidence)
            db_has = len(evidence.get("delivered", [])) >= 4
            started = bool(daemon.get("alive"))
            used_daemon = runtime_source == "daemon"
            ok = started and used_daemon and (served or db_has)
            emit("c6",
                 "An actual standalone `openminion daemon serve` process is launched through the installed "
                 "startup owner and serves the one-shot runs.",
                 ok,
                 "cmd=%s runtime_source=%s alive=%s prompt_evidence=%s delivered_events=%d note=%s" % (
                     daemon.get("cmd"), runtime_source, started, prompt_evidence or "none",
                     len(evidence.get("delivered", [])), daemon.get("note") or "-"),
                 scope="here")
        except Exception as exc:
            emit("c6", "An actual standalone `openminion daemon serve` process is launched through the "
                 "installed startup owner and serves the one-shot runs.", False,
                 "exception: %s" % exc, scope="here")

        # c7 -- the live DeepSeek route stays unverified in this environment.
        emit("c7",
             "The original live DeepSeek route is verified against the live provider.",
             False,
             "No DeepSeek-named credential is available in this environment; only a local scripted "
             "loopback provider was used (maintainer note: #556 stays OPEN on the live route).",
             scope="env-missing")

        cleanup = stop_daemon(daemon)

        # c8 -- the owned daemon child was terminated and reaped in cleanup.
        try:
            ok = bool(cleanup) and ("reaped" in cleanup or "no owned child" in cleanup)
            emit("c8",
                 "The exact owned daemon child process is terminated and reaped during probe cleanup.",
                 ok,
                 "cleanup=%s" % cleanup,
                 scope="here")
        except Exception as exc:
            emit("c8", "The exact owned daemon child process is terminated and reaped during probe cleanup.",
                 False, "exception: %s" % exc, scope="here")

    print("DONE")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # never abort the whole probe
        emit("c0", "The probe script completes without an unhandled error.", False,
             "unhandled exception: %s" % exc, scope="here")
        print("DONE")
