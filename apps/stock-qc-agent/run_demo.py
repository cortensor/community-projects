#!/usr/bin/env python3
"""Run the Stock QC Agent end-to-end on real batch images (demo).

Auth: set OPENROUTER_API_KEY in your environment (never commit it).
The OpenMinion SDK's built-in OpenRouter provider reads it from there.
Free models only by default (see stock_qc/agent.py QC_MODELS).

Usage:
    OPENROUTER_API_KEY=... ./.venv/bin/python run_demo.py [image ...]
Default images: the 5 sample files in demo-input/ (Winter Sports batch).
Outputs: out/results.json, out/<id>.agent.txt, demo-log.md
"""

from __future__ import annotations

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from openminion import ProviderError  # noqa: E402
from stock_qc.agent import QC_MODELS, build_agent  # noqa: E402

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
BATCH_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo-input")
OUT_DIR = os.path.join(PROJECT_DIR, "out")
LOG_PATH = os.path.join(PROJECT_DIR, "demo-log.md")

DEFAULT_IMAGES = [
    "b7-01-skier-powder-turn.webp",
    "b7-04-ski-goggles-helmet.webp",
    "b7-11-ice-skates-closeup.webp",
    "b7-19-frozen-lake-cracks.webp",
    "b7-42-ski-helmet-goggles-flatlay.webp",
]

PROMPT = (
    "QC this stock image file: {path}\n"
    "Inspect it, judge it against the six QC rules, and if it passes write "
    "its metadata. End with the JSON verdict block."
)


def _sanitize_proxy_env() -> None:
    """Drop bracketed IPv6 literals from NO_PROXY.

    httpx (used by the SDK's provider client) fails to parse this VM's
    default NO_PROXY, which contains entries like [fd8b:...:1], with
    ``InvalidURL: Invalid port: ':1]'``. The provider host (openrouter.ai)
    is not in NO_PROXY, so dropping bracketed entries does not change
    routing for provider calls. See docs/BUILDING_BLOCKS_TESTED.md bug #1.
    """
    for key in ("NO_PROXY", "no_proxy"):
        raw = os.environ.get(key, "")
        if not raw:
            continue
        kept = [e for e in raw.split(",") if not e.strip().startswith("[")]
        os.environ[key] = ",".join(kept)


def _auth() -> None:
    _sanitize_proxy_env()
    if not os.environ.get("OPENROUTER_API_KEY", "").strip():
        raise SystemExit(
            "Set OPENROUTER_API_KEY first (free OpenRouter key works): "
            "OPENROUTER_API_KEY=... ./.venv/bin/python run_demo.py"
        )


def _verdict_from(text: str) -> dict:
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    # The agent sometimes emits <verdict>{...}</verdict> instead of a
    # ```json block (run #4, b7-19) — accept that shape too.
    m = re.search(r"<verdict>\s*(\{.*?\})\s*</verdict>", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    # Fallback: some models emit a clear PASS/FAIL header but drop the JSON
    # block (2026-12-18 Nemotron run: 2 correct PASSes, no JSON). Accept an
    # unambiguous header verdict rather than discarding a real judgement.
    if re.search(r"FAILS QC|FAIL QC", text, re.I):
        return {"verdict": "REJECT", "reasons": ["parsed from FAIL header; no JSON block"]}
    m = re.search(r"(?:QC Verdict|Verdict)[:\s*]*(PASS|REJECT|REVIEW|FAIL)", text, re.I)
    if not m:
        # Header-style PASS only (start of a line), not table cells.
        m = re.search(r"^[^\n]*\*\*(PASS|REJECT|REVIEW)\*\*", text, re.M)
    if m:
        v = m.group(1).upper()
        return {"verdict": "REJECT" if v == "FAIL" else v,
                "reasons": ["parsed from verdict header; no JSON block"]}
    return {"verdict": "UNPARSED", "reasons": ["agent reply had no JSON verdict block"]}


def _approve_demo_tool(tool_name: str, args: dict, approval_id: str) -> bool:
    """Auto-approve tool calls for the non-interactive demo run.

    The SDK's default policy (ENFORCE_SAFE_CONFIRM) pauses every write
    tool for a human yes/no; a scripted run has no one to answer, so the
    turn stalls without a verdict. The only write in this workflow is
    write_metadata (local JSON files, reversible), so it is safe to allow.
    See docs/BUILDING_BLOCKS_TESTED.md bug #4.
    """
    print(f"  [approval] auto-allow {tool_name} ({approval_id})", flush=True)
    return True


def run_one(path: str, image_id: str, run_tag: str) -> dict:
    """Run the agent on one image, falling back through the free-model list."""
    errors: list[str] = []
    for model in QC_MODELS:
        try:
            # Unique session per run: reusing a session_id across runs made
            # the SDK refuse the turn ("could not safely update the task
            # conditions", run #4 b7-01). See docs/BUILDING_BLOCKS_TESTED.md.
            result = None
            for attempt in range(3):
                suffix = "" if attempt == 0 else f"-retry{attempt}"
                with build_agent(model, session_id=f"demo-{run_tag}-{image_id}{suffix}") as agent:
                    result = agent.run(
                        PROMPT.format(path=path),
                        timeout_seconds=240,
                        approval_callback=_approve_demo_tool,
                    )
                # SDK flake: the internal task-context update sometimes
                # fails validation and the turn ends with this clarify
                # question instead of a verdict (seen 2026-12-18 on
                # Nemotron + Groq models). A fresh session usually works.
                if "could not safely update the task conditions" not in result.text:
                    break
                print(f"  task-context flake on {image_id}, retrying fresh session", flush=True)
            verdict = _verdict_from(result.text)
            verdict["model"] = model
            meta_path = os.path.join(OUT_DIR, f"metadata-{image_id}.json")
            if verdict.get("verdict") == "PASS" and os.path.isfile(meta_path):
                verdict["metadata_written"] = True
            verdict["raw_reply_file"] = f"out/{image_id}.agent.txt"
            with open(os.path.join(OUT_DIR, f"{image_id}.agent.txt"), "w", encoding="utf-8") as f:
                f.write(result.text)
            return verdict
        except Exception as exc:  # ProviderError, timeouts, rate limits
            errors.append(f"{model}: {type(exc).__name__}: {exc}")
            print(f"  model {model} failed: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
    print(f"  all models failed for {image_id}: {errors}", flush=True)
    return {"verdict": "ERROR", "model": None, "reasons": errors}


def main() -> int:
    names = sys.argv[1:] or DEFAULT_IMAGES
    _auth()
    os.makedirs(OUT_DIR, exist_ok=True)
    run_tag = time.strftime("%Y%m%d-%H%M")
    started = time.strftime("%Y-%m-%d %H:%M WITA", time.localtime())
    results: list[dict] = []
    lines = [
        "# Stock QC Agent — demo log",
        "",
        f"Run: {started}. Model backend: OpenRouter free tier (SDK built-in "
        "openrouter provider). Images: demo-input/ (Winter Sports), "
        "read-only; outputs in out/.",
        "",
    ]
    for name in names:
        image_id = os.path.splitext(name)[0]
        path = name if os.path.isfile(name) else os.path.join(BATCH_DIR, name)
        print(f"[{image_id}] {path}", flush=True)
        t0 = time.time()
        verdict = run_one(path, image_id, run_tag)
        verdict["image"] = name
        verdict["seconds"] = round(time.time() - t0, 1)
        results.append(verdict)
        print(f"  -> {verdict.get('verdict')} ({verdict['seconds']}s, {verdict.get('model')})", flush=True)
        reasons = verdict.get("reasons") or verdict.get("fail_reasons")
        lines += [
            f"## {name}",
            "",
            f"- Verdict: **{verdict.get('verdict')}** (model {verdict.get('model')}, "
            f"{verdict['seconds']}s)",
            f"- Rules: {verdict.get('rules')}",
            f"- Reasons: {reasons}",
            f"- Metadata written: {verdict.get('metadata_written')}",
            "",
        ]
        if name != names[-1]:
            # Free-tier rate limits bite when calls come back-to-back
            # (gemma-4-31b returned 429 in the 2026-12-06 probe); pause
            # between images so the next turn + closure judge get quota.
            print("  pausing 45s before next image (rate-limit spacing)", flush=True)
            time.sleep(45)
    with open(os.path.join(OUT_DIR, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    counts: dict[str, int] = {}
    for r in results:
        counts[r.get("verdict", "?")] = counts.get(r.get("verdict", "?"), 0) + 1
    lines.insert(4, f"Summary: {counts}")
    with open(LOG_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("summary:", counts)
    print("wrote out/results.json and demo-log.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
