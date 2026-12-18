#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #751 (time family on the default daemon route)."""
from __future__ import annotations

import contextlib
import importlib.metadata
import json
import os
import subprocess
import sys

NINE = ["time.now", "time.in_zone", "time.convert", "time.parse_iso", "time.diff",
        "time.format", "time.start_of_day", "time.end_of_day", "time.next_cron"]
BODY_KEYS = ["arguments", "args", "parameters", "input", "tool_arguments", "payload"]
ISO = "2024-01-01T00:00:00+00:00"


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": " ".join(str(observed).split())[:300],
        "bug_specific": bool(bug_specific), "scope": scope,
    }, ensure_ascii=False), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except Exception as exc:
        ok, obs = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)


def main():
    from scripted_provider import ScriptedProvider, configure_openminion
    with contextlib.ExitStack() as stack:
        sp = stack.enter_context(ScriptedProvider(reply="pong"))
        cfg = configure_openminion(sp.base_url)
        try:
            from openminion.api import APIRuntime
        except Exception:
            from openminion.api.runtime import APIRuntime
        from openminion.api.server import dispatch_request
        version = importlib.metadata.version("openminion")
        runtime = APIRuntime.from_config_path(cfg)

        def dump(b):
            try:
                return json.dumps(b, default=str)
            except Exception:
                return str(b)

        def txt(b):
            return dump(b).lower()

        def ok_of(b):
            if not isinstance(b, dict):
                return False
            if b.get("ok") is True or b.get("success") is True:
                return True
            r = b.get("result")
            return isinstance(r, dict) and (r.get("ok") is True or r.get("success") is True)

        def post_tool(rt, name, payload, key):
            body = {} if key is None else {key: payload}
            cands = []
            for path in ("/v1/tools/%s/run" % name, "v1/tools/%s/run" % name):
                try:
                    st, b = dispatch_request("POST", path, cfg, body, runtime=rt)
                    cands.append((int(st), b))
                except Exception as exc:
                    cands.append((599, {"error": str(exc)}))
            for st, b in cands:
                if st == 200 or "tool_not_found" in txt(b):
                    return st, b
            return cands[0] if cands else (599, {})

        def get_path(path):
            cands = []
            for p in (path, path[1:] if path.startswith("/") else "/" + path):
                try:
                    st, b = dispatch_request("GET", p, cfg, None, runtime=runtime)
                    cands.append((int(st), b))
                except Exception as exc:
                    cands.append((599, {"error": str(exc)}))
            for st, b in cands:
                if st == 200:
                    return st, b
            return cands[0] if cands else (599, {})

        # ---- schema introspection (live registered schemas) -------------------
        def spec_dict(spec):
            if isinstance(spec, dict):
                return spec
            if hasattr(spec, "model_dump"):
                try:
                    return spec.model_dump()
                except Exception:
                    pass
            if hasattr(spec, "__dict__"):
                return dict(vars(spec))
            return {}

        def find_schema(d, depth=0):
            if depth > 4 or not isinstance(d, dict):
                return None
            if isinstance(d.get("properties"), dict):
                return d
            for k in ("schema", "input_schema", "parameters", "json_schema", "tool_schema", "definition"):
                v = d.get(k)
                if isinstance(v, dict):
                    r = find_schema(v, depth + 1)
                    if r:
                        return r
            for v in d.values():
                if isinstance(v, dict):
                    r = find_schema(v, depth + 1)
                    if r:
                        return r
            return None

        def get_spec(name):
            tools = getattr(runtime, "tools", None)
            if isinstance(tools, dict):
                return tools.get(name)
            for t in tools or []:
                tn = t.get("name") if isinstance(t, dict) else getattr(t, "name", None)
                if tn == name:
                    return t
            return None

        def schema_props(name):
            spec = get_spec(name)
            if spec is None:
                return {}, set()
            sch = find_schema(spec_dict(spec))
            if not isinstance(sch, dict):
                return {}, set()
            props = sch.get("properties") if isinstance(sch.get("properties"), dict) else {}
            req = set(sch.get("required") or [])
            return props, req

        def guess_value(pname, pschema):
            n = str(pname).lower()
            ptype = ""
            if isinstance(pschema, dict):
                ptype = str(pschema.get("type") or "")
                en = pschema.get("enum")
                if isinstance(en, list) and en:
                    return en[0]
                if "default" in pschema:
                    return pschema["default"]
            if "cron" in n or "expression" in n:
                return "0 0 * * *"
            if n in ("source_timezone", "from_timezone", "src_timezone", "source_zone", "from_zone"):
                return "UTC"
            if n in ("target_timezone", "to_timezone", "dst_timezone", "target_zone", "to_zone"):
                return "Europe/Helsinki"
            if "timezone" in n or n in ("zone", "tz", "tz_name", "timezone_name", "iana"):
                return "Europe/Helsinki"
            if n in ("format", "fmt", "date_format", "strftime"):
                return "iso"
            if n in ("pattern", "template"):
                return "%Y-%m-%d"
            if "epoch" in n or n in ("seconds", "ts"):
                return 1704067200
            if "offset" in n:
                return 0
            if "unit" in n:
                return "hours"
            if "weekday" in n or "day_of_week" in n:
                return "monday"
            if "start" in n or n.startswith("from") or n == "begin":
                return ISO
            if "end" in n or n.startswith("to_") or n == "finish":
                return "2024-01-02T00:00:00+00:00"
            if ptype == "boolean":
                return False
            if ptype in ("integer", "number"):
                return 0
            if ptype == "array":
                return []
            if ptype == "object":
                return {}
            return ISO

        # ---- discover the request body shape accepted by the tool route ------
        tried = []
        key = None
        working = False
        for k in BODY_KEYS:
            try:
                st, b = post_tool(runtime, "time.in_zone", {"timezone": "Europe/Helsinki"}, k)
            except Exception as exc:
                tried.append("%s:exc" % k)
                continue
            tried.append("%s:%s/ok=%s" % (k, st, ok_of(b)))
            if st == 200 and ok_of(b):
                key, working = k, True
                break
        if not working:
            tried.append("tried=%s" % ",".join(tried))

        use_key = key if working else "arguments"

        def command_check(name):
            def run():
                props, req = schema_props(name)
                payload = {}
                for pname, pschema in props.items():
                    v = guess_value(pname, pschema)
                    if v is not None:
                        payload[pname] = v
                st, b = post_tool(runtime, name, payload, use_key)
                good = st == 200 and ok_of(b)
                obs = "props=%s payload=%s status=%s body=%s" % (
                    sorted(props), dump(payload)[:70], st, dump(b)[:120])
                return good, obs
            return run

        # ---- inventory (model-facing exposure) --------------------------------
        INV_PATHS = ["/v1/tools", "/v1/tools/inventory", "/v1/inventory/tools", "/v1/reports/tools",
                     "/v1/runtime/tools", "/v1/tools/list", "/v1/reports/tools/inventory"]

        def collect_names(obj, out):
            if isinstance(obj, dict):
                nm = obj.get("name")
                if isinstance(nm, str):
                    out.append(nm)
                for v in obj.values():
                    collect_names(v, out)
            elif isinstance(obj, list):
                for v in obj:
                    collect_names(v, out)
            return out

        inv_path = None
        inv_body = None
        for p in INV_PATHS:
            st, b = get_path(p)
            if st == 200:
                inv_path, inv_body = p, b
                break
        names = collect_names(inv_body, []) if inv_body is not None else []
        seen = []
        for n in names:
            if n not in seen and all(ch.isalnum() or ch in "._-" for ch in n):
                seen.append(n)
        names = seen

        # ---- CLI helpers (isolated home so the API config is untouched) -------
        cli_home = os.path.join(os.getcwd(), "cli_home")
        os.makedirs(cli_home, exist_ok=True)

        def cli_env():
            env = dict(os.environ)
            env["HOME"] = cli_home
            env["OPENMINION_HOME"] = os.path.join(cli_home, "home")
            env["OPENMINION_DATA_ROOT"] = os.path.join(cli_home, "data")
            env["PYTHONUNBUFFERED"] = "1"
            return env

        def cli_run(args, timeout=150):
            return subprocess.run([sys.executable, "-m", "openminion", *args], cwd=cli_home,
                                  capture_output=True, text=True, timeout=timeout, env=cli_env())

        # ======================= checks ======================================
        check("c1", "The default API/daemon tool route resolves the per-action name time.now and executes it instead of answering tool_not_found.",
              lambda: (lambda r: (r[0] == 200 and ok_of(r[1]),
                                   "v=%s status=%s body=%s shape=%s" % (version, r[0], dump(r[1])[:120], ",".join(tried)[:60])))(
                  post_tool(runtime, "time.now", {}, use_key)), bug_specific=True)

        check("c2", "The default API/daemon tool route resolves time.in_zone and executes it with its own timezone argument.",
              command_check("time.in_zone"), bug_specific=True)

        for idx, nm in enumerate(NINE[2:], start=3):
            check("c%d" % idx, "The default API/daemon tool route resolves %s and executes it with its own registered arguments." % nm,
                  command_check(nm), bug_specific=True)

        def refusal_check():
            st, b = post_tool(runtime, "time.bogus_command", {}, "arguments")
            refused = st in (400, 404, 422) and not ok_of(b)
            alt = any(k in txt(b) for k in ("helsinki", "cron", "in_zone", "start_of_day", "iso"))
            return (refused and not alt), "status=%s body=%s" % (st, dump(b)[:160])

        check("c10", "An unregistered time command name is refused by exact name and is never aliased to another time command.",
              refusal_check, bug_specific=False)

        def canonical_check():
            st_c, b_c = post_tool(runtime, "time", {}, use_key)
            st_n, b_n = post_tool(runtime, "time.now", {}, use_key)
            r1 = b_c.get("result") if isinstance(b_c, dict) and isinstance(b_c.get("result"), dict) else b_c
            r2 = b_n.get("result") if isinstance(b_n, dict) and isinstance(b_n.get("result"), dict) else b_n
            same = isinstance(r1, dict) and isinstance(r2, dict) and sorted(r1.keys()) == sorted(r2.keys())
            good = st_c == 200 and ok_of(b_c) and same
            return good, "canonical status=%s keys=%s | time.now status=%s keys=%s" % (
                st_c, sorted(r1.keys()) if isinstance(r1, dict) else "-", st_n,
                sorted(r2.keys()) if isinstance(r2, dict) else "-")

        check("c11", "The canonical name time resolves only to time.now and never to an alternate time command.",
              canonical_check, bug_specific=True)

        # denied / inactive profile -> zero execution
        def denial_check():
            try:
                text = open(cfg, encoding="utf-8").read()
            except Exception as exc:
                return False, "config unreadable: %s" % exc
            base = None
            try:
                base = json.loads(text)
            except Exception:
                try:
                    import yaml
                    base = yaml.safe_load(text)
                except Exception:
                    base = None
            if not isinstance(base, dict):
                return False, "config not parseable as json/yaml"
            cands = [
                (["runtime", "tools", "time", "enabled"], False),
                (["runtime", "tools", "time"], {"enabled": False}),
                (["runtime", "tools", "time", "allow"], []),
                (["runtime", "tools", "time", "deny"], ["time.now", "time"]),
                (["tools", "time", "enabled"], False),
                (["runtime", "profiles", "default", "active"], False),
                (["runtime", "profile", "active"], False),
                (["profiles", "default", "active"], False),
            ]
            def setp(obj, path, value):
                cur = obj
                for p in path[:-1]:
                    if not isinstance(cur.get(p), dict):
                        cur[p] = {}
                    cur = cur[p]
                cur[path[-1]] = value
            for path, value in cands:
                obj = json.loads(json.dumps(base))
                try:
                    setp(obj, path, value)
                except Exception:
                    continue
                tmp = os.path.join(os.getcwd(), "deny_cfg.json")
                try:
                    open(tmp, "w", encoding="utf-8").write(json.dumps(obj, indent=2))
                    rt2 = APIRuntime.from_config_path(tmp)
                except Exception:
                    continue
                try:
                    st, b = post_tool(rt2, "time.now", {}, "arguments")
                except Exception:
                    continue
                if st == 200 and ok_of(b):
                    continue
                return True, "denied via %s -> status=%s body=%s" % (path, st, dump(b)[:110])
            return False, "no denial knob found; cfgkeys=%s rtkeys=%s tools=%s" % (
                sorted(map(str, base.keys()))[:120],
                sorted(map(str, (base.get("runtime") or {}).keys()))[:60],
                dump((base.get("runtime") or {}).get("tools"))[:80])

        check("c12", "A denied or inactive profile causes zero execution of the time command.", denial_check)

        check("c13", "The model-facing tool inventory still exposes the canonical time tool.",
              lambda: (("time" in names), "inv_path=%s names=%s has_time_now=%s" % (
                  inv_path, ",".join(names[:14])[:150], "time.now" in names)))

        def neighbor_check():
            cand = None
            for pref in ("exec.", "shell.", "file.", "fs.", "cmd."):
                for n in names:
                    if n.startswith(pref):
                        cand = n
                        break
                if cand:
                    break
            if cand is None:
                for n in names:
                    if n != "time" and not n.startswith("time."):
                        cand = n
                        break
            if cand is None:
                return False, "no neighbor tool name available; inventory=%s" % ",".join(names[:12])
            payload = {"command": "echo neighbor-ok"} if cand.startswith("exec.") else {}
            st, b = post_tool(runtime, cand, payload, use_key)
            bad = st == 404 and "tool_not_found" in txt(b)
            return (not bad), "neighbor=%s status=%s body=%s" % (cand, st, dump(b)[:130])

        check("c14", "An unrelated neighboring tool family still resolves over the same route, so the change is time specific.",
              neighbor_check)

        def cli_check():
            try:
                init = cli_run(["config", "init", "--provider", "echo"], timeout=180)
            except Exception as exc:
                return False, "config init failed: %s" % exc
            try:
                r = cli_run(["time", "now"], timeout=240)
            except Exception as exc:
                return False, "cli timeout/err: %s" % exc
            out = ((r.stdout or "") + " " + (r.stderr or "")).strip()
            low = out.lower()
            if "tool_not_found" in low or "tool not found" in low:
                return False, "CLI daemon route answered tool_not_found for time.now: %s" % out[:180]
            if r.returncode == 0 and ("ok" in low) and ("true" in low):
                return True, "CLI ok rc=0 out=%s" % out[:180]
            for kw in ("connection refused", "cannot connect", "not running", "failed to start",
                       "could not connect", "no daemon", "daemon unavailable"):
                if kw in low:
                    return False, "daemon route unavailable (%s): %s" % (kw, out[:150])
            return False, "CLI rc=%s out=%s" % (r.returncode, out[:180])

        check("c15", "The CLI command `openminion time now` succeeds on the default daemon route.",
              cli_check, bug_specific=True)


if __name__ == "__main__":
    main()
