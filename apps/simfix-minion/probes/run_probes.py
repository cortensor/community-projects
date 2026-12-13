"""Building-block probes for OpenMinion, run against the real runtime with the scripted mock model.

Each probe records what actually happened (raw observations) into probes/probe_results.json.
FINDINGS.md is written by hand from that file. Re-run:  python probes/run_probes.py
"""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
HOME = Path(tempfile.mkdtemp(prefix="simfix-probes-"))
os.environ["OPENMINION_DATA_ROOT"] = str(HOME / "data")
os.environ.setdefault("OPENAI_API_KEY", "sk-mock-not-a-real-key")

import openminion  # noqa: E402
from openminion import Agent, AgentOutputValidationError, subagent, tool  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from simfix.agent import run_fix  # noqa: E402
from simfix.config import make_config  # noqa: E402
from simfix.mock_llm import start_background  # noqa: E402

TASKS = ROOT / "tasks"
RESULTS: dict[str, dict] = {}


def mock(mode: str, tag: str):
    log = HOME / f"{tag}.jsonl"
    srv, url = start_background(TASKS, log, mode)
    cfg = make_config(HOME / tag, "mock", base_url=url)
    return srv, str(cfg), log


def reqs(log: Path) -> list[dict]:
    return [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []


def purpose_of(r: dict) -> str:
    req = r["request"]
    tools = r["tools"]
    if tools == ["submit_output"]:
        return "structured:" + str(req["tools"][0]["function"]["parameters"].get("title"))
    sys_txt = "\n".join(m.get("content") or "" for m in req["messages"] if m["role"] == "system"
                        and isinstance(m.get("content"), str))
    who = "reviewer" if "REVIEWER subagent" in sys_txt else ("simfix" if "You are SimFix" in sys_txt else "other")
    return f"agent_loop:{who}" if tools else f"final_text:{who}"


def probe(name):
    def deco(fn):
        def run():
            t0 = time.perf_counter()
            try:
                out = fn()
                out.setdefault("ok", True)
            except Exception as e:  # record, never hide
                out = {"ok": False, "exception": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1200:]}
            out["seconds"] = round(time.perf_counter() - t0, 2)
            RESULTS[name] = out
            print(f"[{name}] {json.dumps(out, default=str)[:300]}")
        return run
    return deco


@probe("P01_output_type_schema_in_prompt")
def p01():
    srv, cfg, log = mock("fix", "p01")

    class Weather(BaseModel):
        city_name_field_x: str
        temp_c: float

    err = ""
    with Agent(instructions="Answer.", output_type=Weather, config_path=cfg) as a:
        try:
            a.run("Give a made up weather for Paris")
        except AgentOutputValidationError as e:
            err = str(e)[:200]
    raw = log.read_text()
    srv.shutdown()
    return {"model_requests": len(reqs(log)),
            "schema_name_sent_to_model": "Weather" in raw,
            "field_name_sent_to_model": "city_name_field_x" in raw,
            "error": err}


@probe("P02_json_string_args_decoded")
def p02():
    from openminion.modules.llm.providers.message_payloads import _normalize_submit_output_arguments
    args = {"satisfied": True, "next_action": "close", "final_answer": '{"status": "fixed"}'}
    out = _normalize_submit_output_arguments("submit_output", dict(args))
    srv, cfg, log = mock("raw_json", "p02")
    rec = run_fix(TASKS / "gray_code", config_path=cfg, approve=lambda *a: True, runs_dir=HOME / "runs")
    srv.shutdown()
    return {"input_final_answer_type": type(args["final_answer"]).__name__,
            "normalized_final_answer_type": type(out["final_answer"]).__name__,
            "e2e_bare_json_answer": {"harness_outcome": rec.outcome, "agent_text": rec.agent_text[:200],
                                     "error": rec.error[:160]}}


@probe("P03_repeat_guard_same_args")
def p03():
    srv, cfg, log = mock("same_purpose", "p03")
    rec = run_fix(TASKS / "gray_code", config_path=cfg, approve=lambda *a: True, runs_dir=HOME / "runs",
                  use_reviewer=False)
    srv.shutdown()
    asked = sum(1 for r in reqs(log) if r["reply"]["kind"] == "tool" and r["reply"]["payload"][0] == "run_testbench")
    guard = any("repeated an identical successful tool batch" in json.dumps(r["request"]) for r in reqs(log))
    return {"run_testbench_requested_by_model": asked,
            "run_testbench_executed": [c["tool"] for c in rec.tool_calls].count("run_testbench"),
            "guard_message_seen": guard, "harness_outcome": rec.outcome,
            "agent_report_status": (rec.agent_report or {}).get("status")}


@probe("P04_subagent_inside_tool")
def p04():
    srv, cfg, log = mock("fix", "p04")
    out = {}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def ping() -> str:
        """Return pong."""
        return "pong"

    holder = {}

    def make_tool(child_tools):
        def delegate() -> str:
            """Delegate to the child agent."""
            try:
                child = subagent(holder["parent"], instructions="child", tools=child_tools, name="child")
                return "child ok: " + (child.run("hi").text or "")[:60]
            except Exception as e:
                return f"child error: {type(e).__name__}: {e}"
        return tool(delegate, min_scope="READ_ONLY", idempotent=True)

    for label, child_tools in (("child_with_tools", [ping]), ("child_without_tools", None)):
        captured = []
        d = make_tool(child_tools)
        orig = d

        @tool(min_scope="READ_ONLY", idempotent=True, name="delegate")
        def delegate_wrapped() -> str:
            """Delegate to the child agent."""
            r = orig()
            captured.append(r)
            return r

        with Agent(instructions="Call delegate once.", tools=[delegate_wrapped], config_path=cfg) as parent:
            holder["parent"] = parent
            parent.run("go")
        out[label] = captured[0][:220] if captured else "(delegate not called)"
    srv.shutdown()
    return out


@probe("P05_denied_confirmation")
def p05():
    srv, cfg, log = mock("fix", "p05")
    rec = run_fix(TASKS / "gray_code", config_path=cfg, approve=lambda *a: False, runs_dir=HOME / "runs")
    rs = reqs(log)
    srv.shutdown()
    return {"agent_text": rec.agent_text, "output_type_error": rec.error[:120],
            "approvals": len(rec.approvals), "patch_applied": bool(rec.diff),
            "model_requests_total": len(rs)}


@probe("P06_no_approval_callback")
def p06():
    srv, cfg, log = mock("fix", "p06")
    calls = []

    def write_note(text: str) -> str:
        """Write a note."""
        calls.append(text)
        return "written"

    with Agent(instructions="Call write_note.", tools=[tool(write_note)], config_path=cfg) as a:
        r = a.run("write a note saying hi")
    srv.shutdown()
    return {"tool_executed": bool(calls), "result_text_head": (r.text or "")[:200],
            "raised": False}


@probe("P07_model_calls_per_run")
def p07():
    srv, cfg, log = mock("fix", "p07")
    rec = run_fix(TASKS / "prio_enc", config_path=cfg, approve=lambda *a: True, runs_dir=HOME / "runs")
    rs = reqs(log)
    srv.shutdown()
    counts: dict[str, int] = {}
    for r in rs:
        k = purpose_of(r)
        counts[k] = counts.get(k, 0) + 1
    tool_calls = len(rec.tool_calls)
    prompt_chars = sum(len(json.dumps(r["request"])) for r in rs)
    return {"outcome": rec.outcome, "tool_calls_executed": tool_calls, "model_requests": len(rs),
            "by_purpose": counts, "total_request_json_chars": prompt_chars}


@probe("P08_grounding_tool_list")
def p08():
    log = HOME / "p07.jsonl"
    rs = reqs(log)
    first_sys = ""
    for r in rs:
        for m in r["request"]["messages"]:
            c = m.get("content")
            if m["role"] == "system" and isinstance(c, str) and "enabled_tools:" in c:
                first_sys = c
                break
        if first_sys:
            break
    m = re.search(r"enabled_tools: (.*)", first_sys)
    names = [n.strip() for n in (m.group(1) if m else "").split(",") if n.strip()]
    offered = sorted({t for r in rs for t in r["tools"]})
    return {"names_listed_in_grounding_line": len(names), "line_truncated_marker": "...[truncated]" in first_sys,
            "sample": names[:8], "tools_actually_offered_across_requests": offered}


@probe("P09_config_permissions")
def p09():
    """Isolated in subprocesses with their own data root."""
    d = HOME / "perm"
    d.mkdir()
    env = {**os.environ, "OPENAI_API_KEY": "sk-mock", "OPENMINION_DATA_ROOT": str(d / "data")}
    setup = [sys.executable, "-m", "openminion", "setup", "--no-chat", "--provider", "openai", "--model", "mock-model"]
    subprocess.run(setup, cwd=d, capture_output=True, text=True, env=env)
    cfg = d / ".openminion" / "agents.json"
    mode_after_setup = oct(stat.S_IMODE(cfg.stat().st_mode))
    os.chmod(cfg, 0o644)
    opener = ("from openminion import Agent\n"
              f"a = Agent(instructions='x', config_path={str(cfg)!r})\n"
              "a.__enter__(); a.__exit__(None, None, None); print('opened')")
    o = subprocess.run([sys.executable, "-c", opener], cwd=d, capture_output=True, text=True, env=env)
    r = subprocess.run(setup, cwd=d, capture_output=True, text=True, env=env)
    return {"mode_after_setup": mode_after_setup,
            "agent_open_with_644": (o.stdout + o.stderr).strip()[-200:],
            "setup_again_with_644_rc": r.returncode, "setup_again_msg": (r.stdout + r.stderr).strip()[-160:],
            "mode_after_second_setup": oct(stat.S_IMODE(cfg.stat().st_mode)),
            "manual_observation": "On the cloud container's mounted project folder, where chmod does not stick, "
                                  "setup failed with: 'Setup failed: Config file permissions must be 600; observed 644.'"}


@probe("P10b_judge_context_after_retry")
def p10b():
    srv, cfg, log = mock("wrong_first", "p10b")
    rec = run_fix(TASKS / "sat_add8", config_path=cfg, approve=lambda *a: True, runs_dir=HOME / "runs")
    srv.shutdown()
    out = []
    for r in reqs(log):
        if purpose_of(r) != "structured:ClosureJudgment":
            continue
        t = "\n".join(m.get("content") or "" for m in r["request"]["messages"] if isinstance(m.get("content"), str))
        who = "reviewer" if "REVIEWER subagent" in t else ("simfix" if "You are SimFix" in t else "other")
        budget = re.search(r"\[context budget: (\d+) evidence candidates were not included", t)
        out.append({"agent": who, "evidence_dropped": int(budget.group(1)) if budget else 0,
                    "sim_statuses_visible_to_judge": re.findall(r"status: (pass|fail)", t)})
    sims = [c["result"]["status"] for c in rec.tool_calls if c["tool"] == "run_testbench"]
    return {"sim_results_in_order": sims, "closure_judge_requests": out, "harness_outcome": rec.outcome}


@probe("P10_judge_context_evidence")
def p10():
    rs = reqs(HOME / "p07.jsonl")
    out = []
    for r in rs:
        if purpose_of(r) != "structured:ClosureJudgment":
            continue
        t = "\n".join(m.get("content") or "" for m in r["request"]["messages"] if isinstance(m.get("content"), str))
        who = "reviewer" if "REVIEWER subagent" in t else ("simfix" if "You are SimFix" in t else "other")
        budget = re.search(r"\[context budget: (\d+) evidence candidates were not included", t)
        statuses = re.findall(r"status: (pass|fail)", t)
        out.append({"agent": who, "evidence_dropped": int(budget.group(1)) if budget else 0,
                    "sim_statuses_visible_to_judge": statuses,
                    "candidate_answer_visible": "action_summary:" in t})
    return {"closure_judge_requests": out}


@probe("P11_text_prefix")
def p11():
    srv, cfg, log = mock("fix", "p11")
    with Agent(instructions="Answer briefly.", config_path=cfg, name="simfix") as a:
        r = a.run("say hi")
    srv.shutdown()
    return {"agent_name_passed": "simfix", "result_text": (r.text or "")[:80]}


@probe("P12_doctor")
def p12():
    srv, cfg, log = mock("fix", "p12")
    r = subprocess.run([sys.executable, "-m", "openminion", "--config", cfg, "doctor"],
                       cwd=Path(cfg).parent.parent, capture_output=True, text=True, timeout=120)
    srv.shutdown()
    out = r.stdout + r.stderr
    return {"rc": r.returncode, "ok": out.count("[OK]"), "warn": out.count("[WARN]"),
            "fail": out.count("[FAIL]"), "fail_lines": [l for l in out.splitlines() if l.startswith("[FAIL]")][:5]}


if __name__ == "__main__":
    for fn in (p01, p02, p03, p04, p05, p06, p07, p08, p10, p10b, p11, p12, p09):
        fn()
    meta = {"openminion_version": getattr(openminion, "__version__", "?"),
            "python": sys.version.split()[0], "date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "model": "scripted mock (simfix/mock_llm.py), not a real model"}
    try:
        from importlib.metadata import version
        meta["openminion_version"] = version("openminion")
    except Exception:
        pass
    out = ROOT / "probes" / "probe_results.json"
    out.write_text(json.dumps({"meta": meta, "results": RESULTS}, indent=2, default=str))
    print(f"\nwrote {out}")
