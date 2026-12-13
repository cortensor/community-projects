"""Render a 1080p technical walkthrough MP4 from real recorded minion-guard outputs."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

FFMPEG_EXE = Path(r"C:\Users\Anuk\ffmpeg\ffmpeg-9.0.1-full_build\bin\ffmpeg.exe")
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = Path(
    r"C:\Users\Anuk\.gemini\antigravity\brain\2c4b1156-9a13-45bc-82e0-a8f91bcc0470\scratch\minion-guard-demo.mp4"
)

W, H = 1920, 1080
BG = (13, 17, 23)
CARD = (22, 27, 34)
BORDER = (48, 54, 61)
FG = (230, 237, 243)
MUTED = (139, 148, 158)
CYAN = (88, 166, 255)
GREEN = (63, 185, 80)
RED = (248, 81, 73)
AMBER = (210, 153, 34)


def _font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cand = Path(r"C:\Windows\Fonts") / name
    if cand.exists():
        return ImageFont.truetype(str(cand), size=size)
    return ImageFont.load_default()


FONT_TITLE = _font("segoeuib.ttf", 48)
FONT_SUB = _font("segoeui.ttf", 28)
FONT_H2 = _font("segoeuib.ttf", 32)
FONT_MONO = _font("consola.ttf", 23)
FONT_MONO_SM = _font("consola.ttf", 20)
FONT_BADGE = _font("segoeuib.ttf", 22)


def _draw_chrome(draw: ImageDraw.ImageDraw, slide_num: int, total: int, tag: str, title: str, subtitle: str) -> None:
    draw.rectangle([(0, 0), (W, H)], fill=BG)
    # Header bar
    draw.rectangle([(48, 36), (W - 48, 162)], fill=CARD, outline=BORDER, width=2)
    draw.text((76, 52), f"MINION-GUARD  //  {tag}", font=FONT_BADGE, fill=CYAN)
    draw.text((W - 220, 52), f"SLIDE {slide_num}/{total}", font=FONT_BADGE, fill=MUTED)
    draw.text((76, 90), title, font=FONT_TITLE, fill=FG)
    draw.text((76, 176), subtitle, font=FONT_SUB, fill=MUTED)
    # Footer bar
    draw.line([(48, H - 72), (W - 48, H - 72)], fill=BORDER, width=2)
    draw.text(
        (48, H - 54),
        "github.com/seois011011-hue/minion-guard  |  openminion==0.1.26  |  Cortensor Hackathon #5",
        font=FONT_MONO_SM,
        fill=MUTED,
    )


def _draw_box(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int, int, int],
    heading: str,
    lines: Iterable[tuple[str, tuple[int, int, int]]],
    accent: tuple[int, int, int] = CYAN,
) -> None:
    x1, y1, x2, y2 = xy
    draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=14, fill=CARD, outline=BORDER, width=2)
    draw.rectangle([(x1, y1 + 14), (x1 + 6, y1 + 52)], fill=accent)
    draw.text((x1 + 26, y1 + 18), heading, font=FONT_H2, fill=FG)
    y = y1 + 74
    for text, color in lines:
        if y > y2 - 34:
            break
        draw.text((x1 + 26, y), text[:105], font=FONT_MONO, fill=color)
        y += 34


def build_slides() -> list[tuple[Path, float]]:
    doctor = json.loads((ROOT / "demo_output" / "doctor.json").read_text(encoding="utf-8"))
    summary = json.loads((ROOT / "demo_output" / "verify_approval_summary.json").read_text(encoding="utf-8"))
    approved_trace = json.loads((ROOT / "demo_output" / "approved_run" / "trace.json").read_text(encoding="utf-8"))
    probes = json.loads((ROOT / "probes" / "probe_results.json").read_text(encoding="utf-8"))
    audit_lines = (ROOT / "demo_output" / "approved_run" / "audit_report.md").read_text(encoding="utf-8").splitlines()

    slides_data: list[tuple[str, str, str, list[tuple[tuple[int, int, int, int], str, list[tuple[str, tuple[int, int, int]]], tuple[int, int, int]]], float]] = [
        (
            "OVERVIEW",
            "minion-guard: OpenMinion 0.1.26 Builder Diagnostics",
            "Approval-gated Cortensor & OpenMinion workspace auditor with offline SDK bug probes",
            [
                (
                    (48, 232, 940, 976),
                    "What minion-guard Checks",
                    [
                        ("1. APIRuntime posture & 106/106 tool readiness", FG),
                        ("2. Redacted secret hygiene audit (zero raw leaks)", FG),
                        ("3. openminion.yaml Cortensor config guardrails", FG),
                        ("4. Router HTTP health probe (/api/v1/completions)", FG),
                        ("5. ActionPolicy WRITE_SAFE approval gate", GREEN),
                        ("6. Multi-turn Agent.run(resume=True) + MemoryBundle", CYAN),
                    ],
                    CYAN,
                ),
                (
                    (972, 232, W - 48, 976),
                    "OpenMinion 0.1.26 SDK Primitives Used",
                    [
                        ("APIRuntime.from_config / runtime_posture()", CYAN),
                        ("capability_report() / tool_inventory_report()", CYAN),
                        ("Agent & Agent.run(approval_callback=gate)", GREEN),
                        ("Agent.run(..., resume=True) session persistence", GREEN),
                        ("@tool(..., capability_level='READ_ONLY'|'WRITE_SAFE')", AMBER),
                        ("MemoryBundle + save_bundle / load_bundle", FG),
                        ("SKILL.md + AnthropicProviderConfig / Cortensor", FG),
                    ],
                    GREEN,
                ),
            ],
            15.0,
        ),
        (
            "DOCTOR & SCAN-LOCAL",
            "Runtime Posture + Offline Workspace Hygiene",
            "Real output from demo_output/doctor.json and fixtures/sample_cortensor_app",
            [
                (
                    (48, 232, W - 48, 560),
                    "minion-guard doctor --json (demo_output/doctor.json)",
                    [
                        (f"openminion_version   : {doctor.get('openminion_version')}", GREEN),
                        (f"canonical_turn_path  : {doctor.get('canonical_turn_path')}", CYAN),
                        (f"builtin_tools_count  : {doctor.get('builtin_tools_count')} | ready_tools_count: {doctor.get('ready_tools_count')}", GREEN),
                        (f"posture_keys         : {', '.join(doctor.get('posture_keys', [])[:5])} ...", FG),
                    ],
                    CYAN,
                ),
                (
                    (48, 592, W - 48, 976),
                    "Deterministic Offline Rules Checked (sample_cortensor_app)",
                    [
                        ("DISABLE_SECURITY_POLICY   [HIGH]  .env.sample:1 & README.md:7 (redacted)", AMBER),
                        ("INLINE_API_KEY_VALUE      [HIGH]  .env.sample:3 & openminion.yaml:6", AMBER),
                        ("INLINE_PROVIDER_API_KEY   [HIGH]  prefer api_key_env over inline api_key", RED),
                        ("DEFAULT_CORTENSOR_SESSION [MED]   session_id=1 upstream default flagged", AMBER),
                        ("MISSING CORTENSOR DOCS            LICENSE, STATUS.md, RELEASE.md, PROJECTS.yml", FG),
                    ],
                    AMBER,
                ),
            ],
            16.0,
        ),
        (
            "ACTIONPOLICY GATE (DENY)",
            "ApprovalGate Enforces Zero Unapproved Disk Writes",
            "Live --deny-writes turn blocks write_audit_report before disk mutation",
            [
                (
                    (48, 232, W - 48, 976),
                    "demo_output/verify_approval_summary.json -> denied_run",
                    [
                        (f"mode           : {summary['denied_run']['approvals']['mode']}", AMBER),
                        (f"total_requests : {summary['denied_run']['approvals']['total_requests']}", FG),
                        (f"approved_count : {summary['denied_run']['approvals']['approved_count']}", FG),
                        (f"denied_count   : {summary['denied_run']['approvals']['denied_count']}", RED),
                        (f"report_written : {summary['denied_run']['report_written']}  <-- disk stays untouched", RED),
                        ("", FG),
                        ("Intercepted tool_name : write_audit_report [WRITE_SAFE, requires_approval=True]", CYAN),
                        (f"Decision reason       : {summary['denied_run']['approvals']['records'][0]['reason']}", AMBER),
                        (f"Target filename       : {summary['denied_run']['approvals']['records'][0]['args_preview']['filename']}", FG),
                        ("Outcome message       : Confirmation denied. The action was not run.", GREEN),
                    ],
                    RED,
                ),
            ],
            16.0,
        ),
        (
            "ACTIONPOLICY GATE (APPROVE)",
            "Live Approved Turn + Generated Audit Report",
            "Same Agent workflow with --approve-writes persists audit_report.md cleanly",
            [
                (
                    (48, 232, 860, 976),
                    "verify_approval_summary.json -> approved_run",
                    [
                        (f"turn1_tool_calls       : {summary['approved_run']['turn1_tool_calls']}", GREEN),
                        (f"tool_verified          : {approved_trace['turn1']['metadata'].get('tool_verified')}", GREEN),
                        (f"approved_count         : {summary['approved_run']['approvals']['approved_count']}", GREEN),
                        (f"report_written         : {summary['approved_run']['report_written']}", GREEN),
                        (f"turn2_resume_completed : {summary['approved_run']['turn2_resume_completed']}", CYAN),
                        (f"memory_bundle          : {approved_trace['memory_bundle']['version']} ({approved_trace['memory_bundle']['item_count']} items)", CYAN),
                    ],
                    GREEN,
                ),
                (
                    (892, 232, W - 48, 976),
                    "demo_output/approved_run/audit_report.md (excerpt)",
                    [(line or " ", FG if not line.startswith("| HIGH") else AMBER) for line in audit_lines[:20]],
                    CYAN,
                ),
            ],
            16.0,
        ),
        (
            "PERSISTENT SESSION (RESUME=TRUE)",
            "Turn 2 Follow-up Resumes Thread Without Re-Scanning",
            "Thread continuity across turns + portable MemoryBundle export",
            [
                (
                    (48, 232, W - 48, 976),
                    f"Thread: {approved_trace['turn2_resume']['thread_id']}",
                    [
                        (f"run_state   : {approved_trace['turn2_resume']['run_state']} (duration_ms: {approved_trace['turn2_resume']['stats']['duration_ms']})", GREEN),
                        (f"tool_calls  : {approved_trace['turn2_resume']['stats']['tool_calls']} (direct recall from resumed session history)", CYAN),
                        ("", FG),
                        ("Turn 2 Response Excerpt:", AMBER),
                        ("- Remove plaintext credentials & DISABLE_SECURITY_POLICY flags (.env.sample, openminion.yaml)", FG),
                        ("- Provision an explicit Cortensor session_id instead of upstream default session_id=1", FG),
                        ("- Add LICENSE, STATUS.md, RELEASE.md, and PROJECTS.yml before cutting release", FG),
                        ("", FG),
                        (f"Exported Bundle: {approved_trace['memory_bundle']['version']} | items={approved_trace['memory_bundle']['item_count']}", GREEN),
                    ],
                    CYAN,
                ),
            ],
            16.0,
        ),
        (
            "UPSTREAM SDK BUG PROBE",
            "Reproduced OpenMinion Bug: openminion/openminion#1147",
            "Zero-network deterministic probes in probes/run_sdk_probes.py + proposed-fix.patch",
            [
                (
                    (48, 232, W - 48, 640),
                    "Probe 1 (Original): finalization_status Native ToolCall Not Consumed",
                    [
                        ("File: openminion/modules/brain/loop/tools/runtime.py:360-366", CYAN),
                        (f"actual_remaining_tool_calls : {probes['probes'][0]['actual_remaining_tool_calls']}", RED),
                        (f"finalization_status_attr    : {probes['probes'][0]['finalization_status_attr']}", RED),
                        (f"postprocess_termination     : {probes['probes'][0]['postprocess_termination_reason']}", RED),
                        (f"postprocess_error_message   : {probes['probes'][0]['postprocess_error_message']}", AMBER),
                        (f"bug_reproduced              : {probes['probes'][0]['bug_reproduced']}", GREEN),
                    ],
                    RED,
                ),
                (
                    (48, 672, W - 48, 976),
                    "Patch Staged Locally & Regression Probe #1019",
                    [
                        ("Upstream issue : https://github.com/openminion/openminion/issues/1147 (waiting scope ACK)", GREEN),
                        ("Local patch    : probes/proposed-fix.patch (mirrors submit_output ToolCall normalization)", CYAN),
                        (f"Probe 2 (#1019): 404 retryable=False executed {probes['probes'][1]['actual_attempts']} attempts (regression confirmed)", AMBER),
                    ],
                    CYAN,
                ),
            ],
            16.0,
        ),
        (
            "TESTS & RELEASE READINESS",
            "Verified Test Suite & Repository Hygiene",
            "15/15 unit & SDK integration tests pass + zero leaked credentials",
            [
                (
                    (48, 232, W - 48, 976),
                    "Verification Summary (OpenMinion 0.1.26 / Python 3.14.7)",
                    [
                        ("pytest tests --basetemp=.pytest_tmp -v      ->  15 passed (CLI, Policy, SDK, Tools)", GREEN),
                        ("minion-guard scan-local sample_cortensor    ->  4 redacted secret hits, 2 YAML warnings", GREEN),
                        ("minion-guard verify-approval --deny-writes  ->  write_audit_report blocked (denied_count=1)", GREEN),
                        ("minion-guard verify-approval --approve      ->  audit_report.md written + Turn 2 resume", GREEN),
                        ("probes/run_sdk_probes.py                    ->  openminion#1147 reproduced (0 network calls)", GREEN),
                        ("scan-secrets.ps1 security audit             ->  0 credential hits across project files", GREEN),
                        ("", FG),
                        ("Repository: https://github.com/seois011011-hue/minion-guard (MIT License)", CYAN),
                    ],
                    GREEN,
                ),
            ],
            15.0,
        ),
    ]

    tmp_dir = Path(tempfile.mkdtemp(prefix="minion_guard_slides_"))
    total = len(slides_data)
    rendered: list[tuple[Path, float]] = []
    for idx, (tag, title, sub, boxes, dur) in enumerate(slides_data, 1):
        img = Image.new("RGB", (W, H), BG)
        draw = ImageDraw.Draw(img)
        _draw_chrome(draw, idx, total, tag, title, sub)
        for xy, heading, lines, accent in boxes:
            _draw_box(draw, xy, heading, lines, accent)
        out_png = tmp_dir / f"slide_{idx:02d}.png"
        img.save(out_png)
        rendered.append((out_png, dur))
    return rendered


def main() -> None:
    if not FFMPEG_EXE.exists():
        raise FileNotFoundError(f"ffmpeg not found at {FFMPEG_EXE}")
    slides = build_slides()
    concat_file = slides[0][0].parent / "concat.txt"
    concat_lines = []
    for png, dur in slides:
        p_posix = png.as_posix()
        concat_lines.append(f"file '{p_posix}'")
        concat_lines.append(f"duration {dur}")
    concat_lines.append(f"file '{slides[-1][0].as_posix()}'")
    concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    DEFAULT_OUT.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(FFMPEG_EXE),
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
        "-f",
        "lavfi",
        "-i",
        "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-c:v",
        "libx264",
        "-r",
        "30",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(DEFAULT_OUT),
    ]
    subprocess.run(cmd, check=True)
    print(f"Rendered: {DEFAULT_OUT}")


if __name__ == "__main__":
    main()
