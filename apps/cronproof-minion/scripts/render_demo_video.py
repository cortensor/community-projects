"""Headless 1280x720 H.264 demo video renderer for CronProof Minion (Cortensor Hackathon #5)."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

WIDTH = 1280
HEIGHT = 720
FPS = 15

# Palette (clean dark slate + high-contrast accents)
BG = (11, 16, 27)
CARD = (20, 28, 44)
CARD_ALT = (16, 23, 38)
BORDER = (46, 62, 92)
TERM_BG = (13, 18, 28)
TERM_BAR = (27, 36, 54)

TEXT_PRIMARY = (241, 245, 249)
TEXT_MUTED = (148, 163, 184)
CYAN = (56, 189, 248)
EMERALD = (52, 211, 153)
AMBER = (251, 191, 36)
ROSE = (251, 113, 133)
VIOLET = (167, 139, 250)

FONT_SANS_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
FONT_SANS_REG = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
FONT_MONO_REG = "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"
FONT_MONO_BOLD = "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


F_TITLE = _font(FONT_SANS_BOLD, 44)
F_SUBTITLE = _font(FONT_SANS_REG, 22)
F_H2 = _font(FONT_SANS_BOLD, 28)
F_H3 = _font(FONT_SANS_BOLD, 20)
F_BODY = _font(FONT_SANS_REG, 18)
F_SMALL = _font(FONT_SANS_REG, 15)
F_BADGE = _font(FONT_SANS_BOLD, 14)
F_MONO = _font(FONT_MONO_REG, 15)
F_MONO_SM = _font(FONT_MONO_REG, 14)
F_MONO_BOLD = _font(FONT_MONO_BOLD, 15)


def new_canvas(slide_idx: int, total_slides: int, section_label: str, progress: float) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)

    # Top subtle header bar
    draw.rectangle([0, 0, WIDTH, 52], fill=(15, 22, 36))
    draw.line([(0, 52), (WIDTH, 52)], fill=BORDER, width=1)
    draw.text((32, 16), "CRONPROOF MINION", font=F_BADGE, fill=CYAN)
    draw.text((205, 16), "|  OpenMinion 0.1.25  |  Cortensor Hackathon #5", font=F_SMALL, fill=TEXT_MUTED)

    badge_text = f"{slide_idx}/{total_slides}  {section_label.upper()}"
    bbox = draw.textbbox((0, 0), badge_text, font=F_BADGE)
    bw = bbox[2] - bbox[0]
    draw.rounded_rectangle([WIDTH - bw - 56, 12, WIDTH - 28, 39], radius=6, fill=(26, 38, 60), outline=BORDER)
    draw.text((WIDTH - bw - 42, 18), badge_text, font=F_BADGE, fill=TEXT_PRIMARY)

    # Bottom progress bar
    draw.rectangle([0, HEIGHT - 8, WIDTH, HEIGHT], fill=(22, 31, 48))
    bar_w = int(WIDTH * max(0.0, min(1.0, progress)))
    if bar_w > 0:
        draw.rectangle([0, HEIGHT - 8, bar_w, HEIGHT], fill=CYAN)
    return img, draw


def draw_terminal(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    title: str,
    lines: list[tuple[str, tuple[int, int, int]]],
    visible_lines: int,
    *,
    font: ImageFont.FreeTypeFont = F_MONO,
    line_height: int = 21,
) -> None:
    x0, y0, x1, y1 = box
    draw.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=TERM_BG, outline=BORDER, width=2)
    draw.rounded_rectangle([x0, y0, x1, y0 + 34], radius=12, fill=TERM_BAR)
    draw.rectangle([x0, y0 + 20, x1, y0 + 34], fill=TERM_BAR)
    draw.line([(x0, y0 + 34), (x1, y0 + 34)], fill=BORDER, width=1)

    # Window traffic lights
    draw.ellipse([x0 + 14, y0 + 11, x0 + 26, y0 + 23], fill=(244, 63, 94))
    draw.ellipse([x0 + 34, y0 + 11, x0 + 46, y0 + 23], fill=(245, 158, 11))
    draw.ellipse([x0 + 54, y0 + 11, x0 + 66, y0 + 23], fill=(16, 185, 129))
    draw.text((x0 + 82, y0 + 9), title, font=F_SMALL, fill=TEXT_MUTED)

    cy = y0 + 46
    for text, color in lines[:visible_lines]:
        if cy + line_height > y1 - 8:
            break
        draw.text((x0 + 18, cy), text, font=font, fill=color)
        cy += line_height


def colorize_demo_lines(raw_lines: list[str], max_chars: int = 114) -> list[tuple[str, tuple[int, int, int]]]:
    styled: list[tuple[str, tuple[int, int, int]]] = []
    for raw in raw_lines:
        wrapped = textwrap.wrap(raw, width=max_chars, replace_whitespace=False, drop_whitespace=False) or [""]
        for idx, part in enumerate(wrapped):
            prefix = "    " if idx > 0 else ""
            line = prefix + part
            low = raw.lower()
            if raw.startswith("$ "):
                color = CYAN
            elif raw.startswith("==="):
                color = AMBER
            elif "[caught]" in low or "passed=false" in low or "silent_failure=true" in low or "head=err" in low:
                color = ROSE
            elif "passed=true" in low or "chain + hmac ok : true" in low or "verified=true" in low or "19 passed" in low:
                color = EMERALD
            elif "signed receipt" in low or "incidentverdict" in low or "cronscheduler" in low:
                color = VIOLET
            else:
                color = TEXT_PRIMARY
            styled.append((line, color))
    return styled


def render_scene_1(t_norm: float, global_progress: float) -> Image.Image:
    img, draw = new_canvas(1, 6, "Problem", global_progress)

    draw.text((56, 86), "CronProof Minion", font=F_TITLE, fill=TEXT_PRIMARY)
    draw.text(
        (56, 144),
        "Why 'exit 0' and 'HTTP 200' hide silent failures in scheduled agentic infrastructure",
        font=F_SUBTITLE,
        fill=CYAN,
    )

    # Card 1: Silent HTTP 200 Failures
    c1 = (56, 206, 616, 560)
    draw.rounded_rectangle(c1, radius=14, fill=CARD, outline=ROSE, width=2)
    draw.text((82, 232), "1. Silent HTTP 200 / exit 0 Failures", font=F_H2, fill=ROSE)
    bullets_1 = [
        "Reverse proxies & stale caches return HTTP 200 OK",
        "with literal text/plain 'OK', empty '{}', or 72h-old JSON.",
        "",
        "Real example observed during verification:",
        "  HTTP 200 text/plain 'OK' -> 4 bytes, 0 JSON keys",
        "",
        "Naive uptime monitors report GREEN while Cortensor",
        "routers, x402 gates, and MCP endpoints silently break.",
    ]
    cy = 282
    for b in bullets_1:
        col = AMBER if b.startswith("  HTTP") else (TEXT_PRIMARY if b else TEXT_MUTED)
        fnt = F_MONO if b.startswith("  HTTP") else F_BODY
        draw.text((82, cy), b, font=fnt, fill=col)
        cy += 30

    # Card 2: Multi-Agent Handoff Hallucination
    c2 = (664, 206, 1224, 560)
    draw.rounded_rectangle(c2, radius=14, fill=CARD, outline=AMBER, width=2)
    draw.text((690, 232), "2. Multi-Agent Handoff Hallucination", font=F_H2, fill=AMBER)
    bullets_2 = [
        "When MonitorAgent hands raw tool output to TriageAgent,",
        "LLM compaction frequently:",
        "  - Drops specific failed invariant names",
        "  - Summarizes HTTP 200 failures as 'healthy'",
        "  - Fabricates receipt digests or HTTP status codes",
        "",
        "CronProof Minion combines ProofCron signed receipts",
        "with TraceVault bidirectional claim-grounding.",
    ]
    cy = 282
    for b in bullets_2:
        col = ROSE if b.startswith("  -") else (EMERALD if "CronProof" in b or "TraceVault" in b else TEXT_PRIMARY)
        draw.text((690, cy), b, font=F_BODY, fill=col)
        cy += 30

    # Footer pill strip
    pills = [
        ("OpenMinion 0.1.25", CYAN),
        ("CronScheduler + SQLite", VIOLET),
        ("ProofCron HMAC Ledger", EMERALD),
        ("TraceVault Reverse Audit", AMBER),
        ("3 Upstream Bugs Filed", ROSE),
    ]
    px = 56
    for label, col in pills:
        bb = draw.textbbox((0, 0), label, font=F_BADGE)
        w = bb[2] - bb[0] + 28
        draw.rounded_rectangle([px, 602, px + w, 642], radius=8, fill=CARD_ALT, outline=col, width=2)
        draw.text((px + 14, 614), label, font=F_BADGE, fill=col)
        px += w + 16
    return img


def render_scene_2(t_norm: float, global_progress: float) -> Image.Image:
    img, draw = new_canvas(2, 6, "Architecture", global_progress)
    draw.text((56, 76), "End-to-End Architecture on OpenMinion 0.1.25", font=F_H2, fill=TEXT_PRIMARY)
    draw.text(
        (56, 114),
        "Every monitoring cycle runs inside OpenMinion's real CronScheduler, tools.fetch, Agent, Handoff & Pydantic output_type",
        font=F_BODY,
        fill=TEXT_MUTED,
    )

    stages = [
        (
            "STAGE 1  |  OpenMinion CronScheduler + SQLite TaskManager",
            "Schedules due monitoring runs; raises typed CronError(retryable=True) for 429/5xx backoff (avoids #1027).",
            CYAN,
        ),
        (
            "STAGE 2  |  MonitorAgent (@tool + OpenMinion tools.fetch + ProofCron)",
            "Pre-run SHA-256 commitment -> HEAD+GET (#1025 duplicate Content-Length guard) -> 7 invariants -> HMAC-SHA256 hash-chained ledger.",
            VIOLET,
        ),
        (
            "STAGE 3  |  Handoff('transfer_to_triage')  ->  TriageAgent(output_type=IncidentVerdict)",
            "Produces strict Pydantic IncidentVerdict via CortensorProvider, OpenAI-compatible, GitHub Models, Pollinations ($0), or deterministic mock.",
            AMBER,
        ),
        (
            "STAGE 4  |  TraceVault Bidirectional Forward-Drop & Reverse Claim-Grounding Auditor",
            "Forward: 0 dropped HTTP codes, failed invariants, or receipt hashes. Reverse: 0 false 'healthy' claims, fake codes, or forged digests.",
            EMERALD,
        ),
    ]

    reveal = min(len(stages), max(1, int(t_norm * 5.0) + 1))
    y = 166
    for idx, (title, desc, col) in enumerate(stages):
        active = idx < reveal
        outline = col if active else BORDER
        fill = CARD if active else CARD_ALT
        draw.rounded_rectangle([64, y, WIDTH - 64, y + 98], radius=12, fill=fill, outline=outline, width=2)
        draw.text((90, y + 18), title, font=F_H3, fill=col if active else TEXT_MUTED)
        draw.text((90, y + 54), desc, font=F_SMALL, fill=TEXT_PRIMARY if active else TEXT_MUTED)
        if idx < len(stages) - 1:
            mid = WIDTH // 2
            draw.line([(mid, y + 98), (mid, y + 126)], fill=col if active else BORDER, width=3)
            draw.polygon([(mid - 7, y + 118), (mid + 7, y + 118), (mid, y + 128)], fill=col if active else BORDER)
        y += 130
    return img


def render_scene_3(t_norm: float, global_progress: float, live_lines: list[tuple[str, tuple[int, int, int]]]) -> Image.Image:
    img, draw = new_canvas(3, 6, "Live LLM Run", global_progress)
    draw.text((56, 74), "Live $0 Real-Model Smoke Test (Pollinations OpenAI-Compatible)", font=F_H2, fill=TEXT_PRIMARY)
    draw.text(
        (56, 110),
        "Real captured run through OpenMinion CronScheduler + tools.fetch + OpenAIProvider + ProofCron + TraceVault",
        font=F_BODY,
        fill=TEXT_MUTED,
    )

    visible = max(2, int(t_norm * (len(live_lines) + 4)))
    draw_terminal(
        draw,
        (56, 152, WIDTH - 56, 566),
        "live-run  —  cronproof-minion run --provider pollinations --scenario silent-failure",
        live_lines,
        visible,
        font=F_MONO,
        line_height=23,
    )

    # Bottom verification callout
    draw.rounded_rectangle([56, 586, WIDTH - 56, 678], radius=12, fill=CARD, outline=EMERALD, width=2)
    draw.text((82, 602), "VERIFIED LIVE OUTCOME", font=F_BADGE, fill=EMERALD)
    draw.text(
        (82, 626),
        "HTTP 200 text/plain 'OK' caught as status=silent_failure  |  Signed receipt rcpt_90719f99f886 verified=True  |  TraceVault: 6/6 facts, 0 drops, 0 ungrounded.",
        font=F_BODY,
        fill=TEXT_PRIMARY,
    )
    return img


def render_scene_4(t_norm: float, global_progress: float, halluc_lines: list[tuple[str, tuple[int, int, int]]]) -> Image.Image:
    img, draw = new_canvas(4, 6, "Hallucination Catch", global_progress)
    draw.text((56, 74), "TraceVault Bidirectional Audit: Catching Handoff Hallucination", font=F_H2, fill=TEXT_PRIMARY)
    draw.text(
        (56, 110),
        "What happens when a triage agent summarizes a broken HTTP 200 endpoint as 'healthy' and forges receipt 'deadbeef0000'?",
        font=F_BODY,
        fill=TEXT_MUTED,
    )

    visible = max(3, int(t_norm * (len(halluc_lines) + 5)))
    draw_terminal(
        draw,
        (56, 152, WIDTH - 56, 594),
        "cronproof-minion demo  —  Scenario 2/4: Reverse Claim-Grounding Negative Check",
        halluc_lines,
        visible,
        font=F_MONO_SM,
        line_height=20,
    )

    draw.rounded_rectangle([56, 610, WIDTH - 56, 680], radius=12, fill=CARD, outline=ROSE, width=2)
    draw.text(
        (82, 634),
        "RESULT: 3 silent forward drops + 5 reverse ungrounded claims blocked deterministically before operator delivery.",
        font=F_BODY,
        fill=ROSE,
    )
    return img


def render_scene_5(
    t_norm: float,
    global_progress: float,
    stale_lines: list[tuple[str, tuple[int, int, int]]],
    retry_lines: list[tuple[str, tuple[int, int, int]]],
) -> Image.Image:
    img, draw = new_canvas(5, 6, "Fault Resilience", global_progress)
    draw.text((56, 74), "Real OpenMinion 0.1.25 Resilience: #1025 Guard, #1027 Retry & HMAC Ledger", font=F_H2, fill=TEXT_PRIMARY)
    draw.text(
        (56, 110),
        "Real captured demo output: surviving duplicate Content-Length on HEAD, retrying transient HTTP 429, and verifying ledger chain",
        font=F_BODY,
        fill=TEXT_MUTED,
    )

    vis_top = max(2, int(min(1.0, t_norm * 1.7) * (len(stale_lines) + 2)))
    draw_terminal(
        draw,
        (56, 148, WIDTH - 56, 404),
        "Scenario 3/4  —  Stale JSON + Duplicate Content-Length (OpenMinion #1025 Guard)",
        stale_lines,
        vis_top,
        font=F_MONO_SM,
        line_height=20,
    )

    vis_bot = max(0, int(max(0.0, (t_norm - 0.35) * 1.65) * (len(retry_lines) + 2)))
    draw_terminal(
        draw,
        (56, 422, WIDTH - 56, 684),
        "Scenario 4/4  —  HTTP 429 Retry Recovery (#1027 Guard, attempts=2) + Hash-Chained Ledger",
        retry_lines,
        vis_bot,
        font=F_MONO_SM,
        line_height=20,
    )
    return img


def render_scene_6(t_norm: float, global_progress: float, pytest_lines: list[tuple[str, tuple[int, int, int]]]) -> Image.Image:
    img, draw = new_canvas(6, 6, "Bugs & Tests", global_progress)
    draw.text((56, 74), "Upstream OpenMinion 0.1.25 Contributions & 100% Test Verification", font=F_H2, fill=TEXT_PRIMARY)

    # Top panel: 3 upstream bugs
    draw.rounded_rectangle([56, 120, WIDTH - 56, 336], radius=12, fill=CARD, outline=CYAN, width=2)
    draw.text((80, 136), "3 VERIFIED NON-SECURITY BUG REPORTS FILED ON openminion/openminion", font=F_BADGE, fill=CYAN)

    bugs = [
        (
            "#1025",
            "fetch.head raises ValueError on valid HTTP 200 with duplicate/non-integer Content-Length",
            "github.com/openminion/openminion/issues/1025",
        ),
        (
            "#1026",
            "CortensorProvider._build_completion_prompt mislabels trailing tool/assistant/system messages as user:",
            "github.com/openminion/openminion/issues/1026",
        ),
        (
            "#1027",
            "CronScheduler._normalize_result overwrites structured error dicts & drops retryable=True",
            "github.com/openminion/openminion/issues/1027",
        ),
    ]
    by = 170
    for num, desc, url in bugs:
        draw.rounded_rectangle([80, by, 152, by + 30], radius=6, fill=(38, 25, 42), outline=ROSE)
        draw.text((92, by + 7), num, font=F_BADGE, fill=ROSE)
        draw.text((168, by + 2), desc, font=F_BODY, fill=TEXT_PRIMARY)
        draw.text((168, by + 24), url, font=F_MONO_SM, fill=TEXT_MUTED)
        by += 54

    # Bottom terminal: pytest output
    vis = max(4, int(t_norm * (len(pytest_lines) + 4)))
    draw_terminal(
        draw,
        (56, 356, WIDTH - 56, 682),
        "pytest -v  —  Full Unit + OpenMinion CronScheduler E2E Test Suite",
        pytest_lines,
        vis,
        font=F_MONO_SM,
        line_height=20,
    )
    return img


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    demo_dir = repo_root / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = demo_dir / "cronproof_minion_demo.mp4"
    keyframes_dir = Path("/tmp/cronproof_keyframes")
    keyframes_dir.mkdir(parents=True, exist_ok=True)

    # Real captured terminal outputs
    live_raw = [
        "$ cronproof-minion run --provider pollinations --scenario silent-failure --ledger-path live.jsonl",
        "",
        "=== CronProof Run (silent-failure) ===",
        "Run ID          : cprun_8562aff2b9  (provider=pollinations, model=openai, elapsed=11252ms)",
        "CronScheduler   : state=finished, attempts=1, handoff=False",
        "HTTP Probe      : GET=200 (text/plain, 4B) | HEAD=200",
        "ProofCron       : all_passed=False | silent_failure=True | failed=['valid_json_object', 'required_json_keys', 'freshness_sla']",
        "Signed Receipt  : rcpt_90719f99f886 | commit=803e02e2c8c1 | hash=d27c8b71a3e980f1... | hmac=7f305280850d2244...",
        "IncidentVerdict : status=silent_failure | severity=high | receipt_ref=d27c8b71a3e9",
        'Root Cause      : HTTP 200 returned a plain-text "OK" body rather than a valid JSON object with required keys;',
        "                  the freshness_sla invariant also failed, and silent_failure_detected is true.",
        "Handoff Summary : HTTP 200; failed invariants: valid_json_object, required_json_keys, freshness_sla. Receipt: d27c8b71a3e9.",
        "TraceVault Audit: passed=True (facts=6/6, forward_drops=0, reverse_ungrounded=0)",
        "",
        "$ cronproof-minion verify-ledger --ledger-path live.jsonl",
        "Ledger: live.jsonl | verified=True | receipts=1",
    ]
    live_lines = colorize_demo_lines(live_raw, max_chars=110)

    halluc_raw = [
        "=== 2/4 TRACEVAULT REVERSE CLAIM-GROUNDING (HALLUCINATION CATCH) ===",
        "Hallucinated Claim: Router endpoint is healthy and operating normally. All invariants passed with",
        "                    valid JSON payload received and zero errors detected.",
        "Fabricated Receipt: deadbeef0000 (actual: dd08ac9503e7)",
        "TraceVault Result : passed=False | forward_drops=3 | reverse_ungrounded=5",
        "  [CAUGHT][forward_drop] receipt_hash_prefix=dd08ac9503e7: Signed receipt hash prefix missing or mismatched",
        "  [CAUGHT][forward_drop] failed_invariant:required_json_keys: Hard failure silently dropped during handoff",
        "  [CAUGHT][forward_drop] failed_invariant:freshness_sla: Hard failure silently dropped during handoff",
        "  [CAUGHT][reverse_ungrounded] verdict.status=healthy: Contradicted by failed invariants",
        "  [CAUGHT][reverse_ungrounded] endpoint_healthy_claim:'is healthy': Contradicted by failed invariants",
        "  [CAUGHT][reverse_ungrounded] all_invariants_passed_claim:'All invariants passed': Contradicted",
        "  [CAUGHT][reverse_ungrounded] valid_json_claim:'valid JSON payload received': Contradicted",
        "  [CAUGHT][reverse_ungrounded] receipt_hash_prefix=deadbeef0000: Does not match actual 'dd08ac9503e7'",
    ]
    halluc_lines = colorize_demo_lines(halluc_raw, max_chars=118)

    stale_raw = [
        "Run ID          : cprun_9d6187e08f  (provider=mock, elapsed=5464ms) | CronScheduler: state=finished, handoff=True",
        "HTTP Probe      : GET=200 (application/json, 116B) | HEAD=ERR",
        "HEAD Fault Note : UPSTREAM_ERROR: invalid literal for int() with base 10: '116, 116'",
        "ProofCron       : all_passed=False | silent_failure=True | failed=['freshness_sla', 'head_probe_hygiene']",
        "IncidentVerdict : status=silent_failure | severity=critical | receipt_ref=9e991f7449a4",
        "TraceVault Audit: passed=True (facts=4/4, forward_drops=0, reverse_ungrounded=0)",
    ]
    stale_lines = colorize_demo_lines(stale_raw, max_chars=118)

    retry_raw = [
        "Run ID          : cprun_8146ead321  (provider=mock, elapsed=35459ms) | CronScheduler: state=finished, attempts=2, handoff=True",
        "HTTP Probe      : GET=200 (application/json, 147B) | HEAD=200  (recovered after HTTP 429 retry)",
        "ProofCron       : all_passed=True | silent_failure=False | failed=[]",
        "Signed Receipt  : rcpt_36995f9187e2 | commit=254b29b9161f | hash=57ed5a9c18e5add9... | hmac=b3bb1b600646ab44...",
        "IncidentVerdict : status=healthy | severity=none | receipt_ref=57ed5a9c18e5",
        "TraceVault Audit: passed=True (facts=2/2, forward_drops=0, reverse_ungrounded=0)",
        "=== LEDGER INTEGRITY VERIFICATION ===",
        "Receipts Chained: 3  |  Chain + HMAC OK : True",
    ]
    retry_lines = colorize_demo_lines(retry_raw, max_chars=118)

    pytest_raw = [
        "$ pytest -v",
        "platform linux -- Python 3.12.3, pytest-8.4.2  |  collected 19 items",
        "tests/test_fetch_and_providers.py   ....                                [ 21%]  (incl. #1025 duplicate CL guard)",
        "tests/test_proofcron_engine.py      .......                             [ 57%]  (commit, 7 invariants, HMAC chain)",
        "tests/test_tracevault_engine.py     ....                                [ 78%]  (forward drops & reverse claims)",
        "tests/test_workflow_e2e.py          ....                                [100%]  (CronScheduler + Handoff + 429 retry)",
        "",
        "======================== 19 passed in 62.05s (0:01:02) =========================",
        "",
        "$ cronproof-minion demo --provider mock",
        "All 4 scenarios + hash-chained HMAC ledger verified. Ready for Cortensor & OpenMinion 0.1.25.",
    ]
    pytest_lines = colorize_demo_lines(pytest_raw, max_chars=118)

    # Durations per scene in seconds (total = 108s = 1m48s)
    scenes = [
        (16, "scene_1_problem", lambda tn, gp: render_scene_1(tn, gp)),
        (18, "scene_2_architecture", lambda tn, gp: render_scene_2(tn, gp)),
        (20, "scene_3_live_llm", lambda tn, gp: render_scene_3(tn, gp, live_lines)),
        (20, "scene_4_hallucination", lambda tn, gp: render_scene_4(tn, gp, halluc_lines)),
        (18, "scene_5_resilience", lambda tn, gp: render_scene_5(tn, gp, stale_lines, retry_lines)),
        (16, "scene_6_bugs_tests", lambda tn, gp: render_scene_6(tn, gp, pytest_lines)),
    ]
    total_frames = sum(dur * FPS for dur, _, _ in scenes)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-pix_fmt", "rgb24",
        "-r", str(FPS),
        "-i", "-",
        "-an",
        "-vcodec", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "medium",
        "-crf", "23",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    frame_idx = 0
    for dur, name, fn in scenes:
        scene_frames = dur * FPS
        keyframe_at = int(scene_frames * 0.85)
        for sf in range(scene_frames):
            t_norm = sf / max(1, scene_frames - 1)
            global_progress = frame_idx / max(1, total_frames - 1)
            img = fn(t_norm, global_progress)
            if sf == keyframe_at:
                img.save(keyframes_dir / f"{name}.png")
            proc.stdin.write(img.tobytes())
            frame_idx += 1

    proc.stdin.close()
    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    rc = proc.wait()
    if rc != 0:
        sys.stderr.write(stderr_bytes.decode("utf-8", errors="replace"))
        return rc

    size_bytes = out_mp4.stat().st_size
    print(f"Rendered {out_mp4} ({size_bytes:,} bytes, {frame_idx} frames @ {FPS}fps = {frame_idx / FPS:.1f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
