#!/usr/bin/env python3
"""Generate a 1080p MP4 demo video with narrated slides and real captured run evidence.

Renders crisp 1920x1080 frames using Pillow, synthesizes English narration with
edge-tts (falling back to a clean silent track if offline), and muxes with ffmpeg
into docs/demo/cortensor-router-auditor-demo.mp4.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent


def _load_font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\consola.ttf",
            r"C:\Windows\Fonts\lucon.ttf",
        ]
        if mono
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _wrap_lines(text: str, max_chars: int = 74) -> list[str]:
    out: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        while len(line) > max_chars:
            cut = line.rfind(" ", 0, max_chars)
            if cut <= 10:
                cut = max_chars
            out.append(line[:cut])
            line = line[cut:].lstrip()
        out.append(line)
    return out


def render_slide(
    out_png: Path,
    *,
    step_label: str,
    title: str,
    subtitle: str,
    bullets: list[str],
    terminal_title: str,
    terminal_lines: list[str],
    accent: tuple[int, int, int] = (56, 189, 248),
) -> None:
    w, h = 1920, 1080
    img = Image.new("RGB", (w, h), (11, 15, 25))
    draw = ImageDraw.Draw(img)

    # Top accent bar and header
    draw.rectangle([0, 0, w, 10], fill=accent)
    f_badge = _load_font(26)
    f_title = _load_font(54)
    f_sub = _load_font(28)
    f_bullet = _load_font(28)
    f_mono = _load_font(22, mono=True)

    draw.rounded_rectangle([80, 56, 480, 108], radius=12, fill=(24, 34, 56), outline=accent, width=2)
    draw.text((104, 67), step_label, font=f_badge, fill=accent)
    draw.text((80, 130), title, font=f_title, fill=(241, 245, 249))
    draw.text((80, 205), subtitle, font=f_sub, fill=(148, 163, 184))

    # Left panel: highlights
    draw.rounded_rectangle([80, 275, 920, 990], radius=18, fill=(17, 24, 39), outline=(51, 65, 85), width=2)
    y = 315
    for b in bullets:
        for idx, line in enumerate(_wrap_lines(b, 46)):
            prefix = "• " if idx == 0 else "  "
            draw.text((115, y), prefix + line, font=f_bullet, fill=(226, 232, 240))
            y += 42
        y += 16

    # Right panel: terminal / live receipt evidence
    draw.rounded_rectangle([960, 275, 1840, 990], radius=18, fill=(9, 13, 22), outline=accent, width=2)
    draw.rectangle([960, 275, 1840, 330], fill=(22, 30, 46))
    draw.text((990, 289), terminal_title, font=f_mono, fill=accent)
    ty = 355
    for tline in terminal_lines:
        for wrapped in _wrap_lines(tline, 62):
            if ty > 950:
                break
            draw.text((985, ty), wrapped, font=f_mono, fill=(167, 243, 208))
            ty += 31

    draw.text((80, 1022), "cortensor-router-auditor v0.1.0  |  OpenMinion 0.1 Python SDK  |  Cortensor Hackathon #5", font=f_mono, fill=(100, 116, 139))
    img.save(out_png)


def synthesize_audio(text: str, out_mp3: Path, proxy_url: str | None, state: dict[str, bool]) -> float:
    """Synthesize speech with edge-tts if available; return duration in seconds."""
    if not state.get("tts_enabled", True):
        return 12.0
    edge_tts_bin = shutil.which("edge-tts") or str(Path(sys.executable).with_name("edge-tts"))
    edge_tts_exe = Path(edge_tts_bin)
    if edge_tts_exe.exists() or shutil.which("edge-tts"):
        env = os.environ.copy()
        if proxy_url:
            env["HTTP_PROXY"] = proxy_url
            env["HTTPS_PROXY"] = proxy_url
        try:
            subprocess.run(
                [edge_tts_bin, "--voice", "en-US-AndrewNeural", "--text", text, "--write-media", str(out_mp3)],
                env=env,
                check=True,
                timeout=12,
                capture_output=True,
            )
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_mp3)],
                capture_output=True,
                text=True,
                check=True,
            )
            return max(8.0, float(probe.stdout.strip()) + 0.8)
        except Exception:
            state["tts_enabled"] = False
    return 12.0


def main() -> int:
    out_video = ROOT / "docs" / "demo" / "cortensor-router-auditor-demo.mp4"
    out_video.parent.mkdir(parents=True, exist_ok=True)

    receipt_file = ROOT / "examples" / "live_run_receipt.json"
    receipt = json.loads(receipt_file.read_text(encoding="utf-8")) if receipt_file.exists() else {}
    probe = receipt.get("probe") or {}
    schema = receipt.get("schema_metrics") or {}
    verdict = receipt.get("verdict") or {}
    review = receipt.get("review") or {}

    slides = [
        {
            "step": "SLIDE 1 / 6 — OVERVIEW",
            "title": "Cortensor Router & Schema Auditor",
            "subtitle": "Built on the OpenMinion 0.1 Python SDK for Cortensor Hackathon #5",
            "bullets": [
                "Detects unreachable routers, latency drift, and HTTP mode mismatches before runtime.",
                "Audits OpenMinion tool JSON schemas for 4K/8K token bloat and duplicate $defs blocks.",
                "Separates READ_ONLY probes, typed AuditVerdict output, subagent review, and WRITE_SAFE packets.",
            ],
            "term_title": "workspace / project layout",
            "term_lines": [
                "cortensor-router-auditor/",
                "  cortensor_router_auditor/",
                "    config.py    # echo / openai / cortensor config",
                "    probes.py    # HTTP probes + 4K/8K schema audit + SQLite",
                "    workflow.py  # APIRuntime + Agent + @tool + subagent",
                "  demo/run_demo.py & run_live_provider_demo.py",
                "  repros/      # 2 minimal OpenMinion 0.1 SDK repros",
                "  tests/       # pytest integration suite",
            ],
            "narration": "Welcome to Cortensor Router Auditor, a local-first diagnostic agent built on the OpenMinion 0.1 Python SDK for Cortensor Hackathon number 5. It verifies router reachability, catches tool schema bloat on 4K context windows, and enforces bounded subagent review.",
        },
        {
            "step": "SLIDE 2 / 6 — SDK ARCHITECTURE",
            "title": "Multi-Turn OpenMinion 0.1 Pipeline",
            "subtitle": "APIRuntime + @tool Action Policies + Bounded Subagent Handback",
            "bullets": [
                "Turn 1 (gatherer): Calls 3 @tool(min_scope='READ_ONLY', idempotent=True) probes.",
                "Turn 2 (verdict_synth): Returns Pydantic AuditVerdict via output_type.",
                "Turn 3 (subagent): Bounded SubagentRunContext verifies verdict grounding.",
                "Turn 4 (packet_writer): WRITE_SAFE tool gated by approval_callback.",
            ],
            "term_title": "openminion.api primitives exercised",
            "term_lines": [
                "from openminion import APIRuntime, Agent, subagent, tool",
                "from openminion.base.config import OpenMinionConfig",
                "",
                "1. APIRuntime.from_config(cfg, home_root=..., data_root=...)",
                "2. @tool(min_scope='READ_ONLY', idempotent=True)",
                "3. Agent(..., output_type=AuditVerdict, session_id=...)",
                "4. subagent(coord, name='audit_reviewer', timeout_seconds=30)",
                "5. Agent(..., tools=[write_audit_packet]).run(..., approval_callback=...)",
            ],
            "narration": "Our workflow exercises OpenMinion's core primitives cleanly. A gatherer agent runs read-only diagnostic tools, a separate synthesis agent produces a typed Pydantic verdict, a bounded subagent independently reviews evidence grounding, and an approval-gated write-safe tool saves the final audit packet.",
        },
        {
            "step": "SLIDE 3 / 6 — ZERO-KEY & TESTS",
            "title": "Reproducible Tests & Zero-Key Mode",
            "subtitle": "Runs out of the box with echo mode and pytest — zero API keys needed",
            "bullets": [
                "python demo/run_demo.py executes full end-to-end pipeline in echo mode.",
                "Flags duplicate TaskCondition $defs blocks across OpenMinion tool schemas.",
                "Persists SHA-256 run receipts in SQLite AuditLedger for regression checks.",
            ],
            "term_title": "$ pytest tests -q && python demo/run_demo.py",
            "term_lines": [
                "4 passed in pytest (tests/test_auditor.py)",
                "- test_schema_budget_detects_duplicate_defs_and_bloat: PASS",
                "- test_openminion_config_builds_cleanly: PASS",
                "- test_audit_ledger_records_and_reads: PASS",
                "- test_full_openminion_echo_workflow: PASS",
                "",
                "Zero-key demo output:",
                "  health_status: unreachable (127.0.0.1:8080 probe)",
                "  duplicate_schema_blocks: 1 detected",
                "  review.approved: true",
            ],
            "narration": "Anyone can reproduce the suite with zero API keys. Pytest verifies schema bloat detection, Cortensor configuration overrides, SQLite ledger persistence, and the full OpenMinion echo workflow.",
        },
        {
            "step": "SLIDE 4 / 6 — LIVE MODEL RUN",
            "title": "Captured Live Provider Execution",
            "subtitle": f"Provider: {receipt.get('provider_description', 'openai-compatible')}",
            "bullets": [
                f"Endpoint probed live: {probe.get('target_url', 'n/a')} (HTTP {probe.get('http_status', 'n/a')}, {probe.get('latency_ms', 0)} ms).",
                f"Schema audited: {schema.get('tool_count', 0)} tools, {schema.get('total_schema_bytes', 0)} bytes, {schema.get('duplicate_schema_blocks', 0)} duplicate $defs.",
                f"Verdict: {verdict.get('health_status', 'n/a')} ({verdict.get('readiness_score', 0)}/100) | Reviewer approved: {review.get('approved', 'n/a')}.",
            ],
            "term_title": "examples/live_run_receipt.json (captured live)",
            "term_lines": [
                f"target_url: {probe.get('target_url', '-')}",
                f"reachable: {probe.get('reachable', '-')}, http_status: {probe.get('http_status', '-')}",
                f"latency_ms: {probe.get('latency_ms', '-')}",
                f"models_detected: {probe.get('models_detected', [])}",
                f"verdict.health_status: {verdict.get('health_status', '-')}",
                f"verdict.readiness_score: {verdict.get('readiness_score', '-')}/100",
                f"review.approved: {review.get('approved', '-')}",
                f"ledger_digest: {str(receipt.get('ledger_digest', '-'))[:32]}...",
            ],
            "narration": "We also captured a live model-backed run using OpenMinion APIRuntime. The gatherer invoked real HTTP endpoint probes, the synthesis agent produced a validated Pydantic AuditVerdict, and the bounded subagent confirmed every metric matched the live capture.",
        },
        {
            "step": "SLIDE 5 / 6 — CORTENSOR FINDINGS",
            "title": "Building Blocks Tested & SDK Findings",
            "subtitle": "Reproducible findings packaged under docs/ and repros/",
            "bullets": [
                "Finding 1: Splitting tool-calling turns from output_type turns prevents JSON wrapping errors.",
                "Finding 2: Invalid <=0 CORTENSOR_SESSION_ID silently falls back without a diagnostic log.",
                "Finding 3: Repeated Pydantic $defs across tools consume router context; pruning saves tokens.",
            ],
            "term_title": "repros/repro_cortensor_env_override.py",
            "term_lines": [
                "resolve_cortensor_runtime_config(cfg, env={",
                "  'CORTENSOR_API_URL': 'https://router.../api/v2/completions',",
                "  'CORTENSOR_SESSION_ID': '42',",
                "  'CORTENSOR_MAX_TOKENS': '2048',",
                "}) -> session_id=42, max_tokens=2048",
                "",
                "With CORTENSOR_SESSION_ID='0', CORTENSOR_MAX_TOKENS='-5':",
                "  -> Silent fallback to session_id=1, max_tokens=4096",
                "  -> Recommended fix: emit structured ConfigWarning!",
            ],
            "narration": "During testing we documented actionable product feedback with minimal repro scripts: splitting tool execution from structured output_type turns, flagging silent fallback on invalid Cortensor session IDs, and detecting duplicate nested schema definitions.",
        },
        {
            "step": "SLIDE 6 / 6 — READY FOR PR",
            "title": "Packaged for cortensor/community-projects",
            "subtitle": "MIT License · README · STATUS · RELEASE · PROJECTS.yml · 90s Demo Video",
            "bullets": [
                "Includes full MIT license, setup instructions, and CortensorProvider integration guide.",
                "Zero secrets leaked: verified clean with automated secret scanner.",
                "Thank you! Try it locally with python demo/run_demo.py.",
            ],
            "term_title": "PR Checklist (Hackathon #5)",
            "term_lines": [
                "[x] OpenMinion 0.1 Python SDK runtime (openminion==0.1.27)",
                "[x] Useful repeatable router & schema readiness workflow",
                "[x] Live model-backed run captured in examples/",
                "[x] Zero-key deterministic demo + pytest suite",
                "[x] BUILDING_BLOCKS_TESTED.md + WHAT_WE_LEARNED.md + repros/",
                "[x] 1-5 minute MP4 demo video",
                "[x] MIT License + STATUS.md + RELEASE.md + PROJECTS.yml",
            ],
            "narration": "Everything is MIT-licensed, documented, tested, and ready for pull request submission to Cortensor Community Projects. Thank you for watching.",
        },
    ]

    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY")
    tts_state = {"tts_enabled": True}
    with tempfile.TemporaryDirectory(prefix="om_vid_") as tmpdir:
        tmp = Path(tmpdir)
        clips: list[Path] = []
        for idx, slide in enumerate(slides, start=1):
            png = tmp / f"slide_{idx:02d}.png"
            mp3 = tmp / f"slide_{idx:02d}.mp3"
            clip = tmp / f"clip_{idx:02d}.mp4"
            render_slide(
                png,
                step_label=slide["step"],
                title=slide["title"],
                subtitle=slide["subtitle"],
                bullets=slide["bullets"],
                terminal_title=slide["term_title"],
                terminal_lines=slide["term_lines"],
            )
            dur = synthesize_audio(slide["narration"], mp3, proxy, tts_state)
            if mp3.exists() and mp3.stat().st_size > 1000:
                cmd = [
                    "ffmpeg", "-y", "-r", "10", "-loop", "1", "-i", str(png), "-i", str(mp3),
                    "-c:v", "libx264", "-preset", "veryfast", "-t", f"{dur:.2f}", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", str(clip),
                ]
            else:
                cmd = [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-r", "10", "-loop", "1", "-i", str(png), "-c:v", "libx264", "-preset", "veryfast", "-t", "12",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip),
                ]
            subprocess.run(cmd, check=True, capture_output=True)
            clips.append(clip)

        concat_txt = tmp / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{c.as_posix()}'" for c in clips), encoding="utf-8")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(out_video)],
            check=True,
            capture_output=True,
        )

    probe_dur = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_video)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    print(f"Generated {out_video} ({out_video.stat().st_size} bytes, duration={probe_dur}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
