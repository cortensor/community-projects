"""Render 1920x1080 H.264 walkthrough MP4 from captured demo_transcript.json."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path
from typing import Any

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

WIDTH = 1920
HEIGHT = 1080
FPS = 15

BG = (11, 16, 32)
CARD = (17, 24, 39)
TERM_BG = (7, 11, 22)
BORDER = (38, 52, 74)
ACCENT = (56, 189, 248)
GREEN = (52, 211, 153)
AMBER = (251, 191, 36)
TEXT = (241, 245, 249)
MUTED = (148, 163, 184)


def _load_font(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    win_fonts = Path(r"C:\Windows\Fonts")
    for name in candidates:
        fp = win_fonts / name
        if fp.exists():
            return ImageFont.truetype(str(fp), size=size)
    return ImageFont.load_default()


FONT_TITLE = _load_font(("segoeuib.ttf", "arialbd.ttf"), 36)
FONT_HERO = _load_font(("segoeuib.ttf", "arialbd.ttf"), 54)
FONT_SUB = _load_font(("segoeui.ttf", "arial.ttf"), 22)
FONT_BADGE = _load_font(("segoeuib.ttf", "arialbd.ttf"), 18)
FONT_MONO = _load_font(("consola.ttf", "lucon.ttf"), 20)
FONT_MONO_BOLD = _load_font(("consolab.ttf", "consola.ttf"), 21)


def _wrap_lines(raw_text: str, width_chars: int = 104) -> list[str]:
    lines: list[str] = []
    for raw in raw_text.splitlines():
        if not raw.strip():
            lines.append("")
            continue
        wrapped = textwrap.wrap(
            raw,
            width=width_chars,
            replace_whitespace=False,
            drop_whitespace=False,
            break_long_words=True,
            break_on_hyphens=False,
        )
        lines.extend(wrapped or [""])
    return lines


def _line_color(line: str) -> tuple[int, int, int]:
    stripped = line.lstrip()
    if stripped.startswith(("$ ", "[Turn ", "[SQLite", "[GET ", "[POST ", "[Cortensor", "[oss-", "[gemma4", "[qwen", "[Groq", "[Gemma")):
        return ACCENT
    if "passed" in line.lower() or '"ok": true' in line or "-> Wrote" in line or "valid_json=1.0" in line:
        return GREEN
    if "DENY" in line or "HTTP 503" in line or "HTTP 502" in line or "EMPTY_PROVIDER_RESPONSE" in line or "upstream_bug_detected" in line:
        return AMBER
    return TEXT


def _draw_progress_bar(draw: ImageDraw.ImageDraw, fraction: float) -> None:
    bar_y = HEIGHT - 12
    draw.rectangle((0, bar_y, WIDTH, HEIGHT), fill=(22, 30, 48))
    fill_w = int(WIDTH * max(0.0, min(1.0, fraction)))
    if fill_w > 0:
        draw.rectangle((0, bar_y, fill_w, HEIGHT), fill=ACCENT)


def _render_intro_frame(progress: float) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)

    card_box = (120, 140, WIDTH - 120, HEIGHT - 140)
    draw.rounded_rectangle(card_box, radius=20, fill=CARD, outline=BORDER, width=2)

    draw.rounded_rectangle((180, 210, 560, 254), radius=10, fill=(20, 39, 64), outline=ACCENT, width=1)
    draw.text((202, 220), "CORTENSOR HACKATHON #5 DEMO", font=FONT_BADGE, fill=ACCENT)

    draw.text((180, 290), "cortensor-bridge v0.2.0", font=FONT_HERO, fill=TEXT)
    draw.text(
        (180, 368),
        "OpenMinion 0.1.25 Local Manifest Plugin & Streamed Cutover Workbench",
        font=FONT_TITLE,
        fill=MUTED,
    )

    bullets = [
        "1. Reusable openminion.tools plugin (probe_endpoint, check_tool_fidelity, audit_posture, write_cutover_profile)",
        "2. Deterministic zero-key Cortensor Router & Portal Fault Simulator",
        "3. Live Cortensor Portal (api.cortensor.app/v1) PoI fidelity, SSE, tool calls & Brain diagnostics",
        "4. Streamed submit_turn() cutover (Gemini 3.1), Groq/Gemma 4 telemetry & 11/11 pytest suite",
        "5. Four OpenMinion issues (#1009-#1012) confirmed 4/4 on dev (Draft PRs #1013-#1015)",
    ]
    y = 465
    for b in bullets:
        draw.text((190, y), b, font=FONT_SUB, fill=TEXT)
        y += 54

    draw.text(
        (180, HEIGHT - 220),
        "Every terminal frame in this walkthrough is captured from real CLI, simulator, and model runs.",
        font=FONT_SUB,
        fill=GREEN,
    )
    _draw_progress_bar(draw, progress)
    return img


def _render_scene_frame(
    scene: dict[str, Any],
    scene_idx: int,
    total_scenes: int,
    visible_line_count: int,
    all_lines: list[str],
    progress: float,
) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)

    # Top header bar
    draw.rectangle((0, 0, WIDTH, 86), fill=CARD)
    draw.line((0, 86, WIDTH, 86), fill=BORDER, width=2)
    draw.text((64, 26), "cortensor-bridge", font=FONT_TITLE, fill=TEXT)
    draw.text((390, 34), "openminion==0.1.25  |  Python 3.15.2  |  MIT", font=FONT_SUB, fill=MUTED)

    # Chapter pills on top right
    pill_x = WIDTH - 64 - (total_scenes * 56)
    for i in range(total_scenes):
        px1 = pill_x + i * 56
        px2 = px1 + 44
        active = i == scene_idx
        fill = ACCENT if active else (24, 34, 54)
        txt_col = (10, 15, 28) if active else MUTED
        draw.rounded_rectangle((px1, 24, px2, 62), radius=8, fill=fill)
        draw.text((px1 + 15, 32), str(i + 1), font=FONT_BADGE, fill=txt_col)

    # Scene title + subtitle
    draw.text((64, 110), scene["title"], font=FONT_TITLE, fill=TEXT)
    draw.text((64, 158), scene["subtitle"], font=FONT_SUB, fill=MUTED)

    # Terminal container
    term_box = (64, 204, WIDTH - 64, HEIGHT - 48)
    draw.rounded_rectangle(term_box, radius=14, fill=TERM_BG, outline=BORDER, width=2)

    # Command header inside terminal
    draw.rounded_rectangle((66, 206, WIDTH - 66, 262), radius=12, fill=(15, 23, 42))
    draw.line((64, 262, WIDTH - 64, 262), fill=BORDER, width=1)
    draw.text((90, 222), f"$ {scene['command']}", font=FONT_MONO_BOLD, fill=ACCENT)

    # Output lines (windowed smoothly to last 23 lines so text never clips)
    max_visible = 23
    shown = all_lines[:visible_line_count]
    if len(shown) > max_visible:
        shown = shown[-max_visible:]

    y = 282
    line_h = 31
    for line in shown:
        draw.text((90, y), line, font=FONT_MONO, fill=_line_color(line))
        y += line_h

    _draw_progress_bar(draw, progress)
    return img


def main() -> int:
    demo_dir = Path(__file__).resolve().parent
    transcript_path = demo_dir / "demo_transcript.json"
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    scenes = transcript["scenes"]

    prepared: list[tuple[dict[str, Any], list[str], int]] = []
    intro_frames = FPS * 4
    outro_frames = FPS * 4
    total_frames = intro_frames + outro_frames

    for sc in scenes:
        lines = _wrap_lines(sc["output"], width_chars=104)
        reveal_frames = max(FPS * 8, len(lines) * 4)
        hold_frames = FPS * 7
        sc_frames = reveal_frames + hold_frames
        prepared.append((sc, lines, sc_frames))
        total_frames += sc_frames

    out_mp4 = demo_dir / "cortensor_bridge_demo.mp4"
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    frame_idx = 0

    try:
        # Intro
        for _ in range(intro_frames):
            img = _render_intro_frame(frame_idx / max(1, total_frames - 1))
            proc.stdin.write(img.tobytes())
            frame_idx += 1

        # Scenes
        for sc_idx, (sc, lines, sc_frames) in enumerate(prepared):
            hold_frames = FPS * 7
            reveal_frames = sc_frames - hold_frames
            n_lines = max(1, len(lines))
            last_img: Image.Image | None = None
            last_count = -1
            for f in range(sc_frames):
                if f < reveal_frames:
                    vis = max(1, int(((f + 1) / reveal_frames) * n_lines))
                else:
                    vis = n_lines
                # Re-render only when visible lines or progress pixel changes
                if last_img is None or vis != last_count or (f % 3 == 0):
                    last_img = _render_scene_frame(
                        sc,
                        sc_idx,
                        len(prepared),
                        vis,
                        lines,
                        frame_idx / max(1, total_frames - 1),
                    )
                    last_count = vis
                proc.stdin.write(last_img.tobytes())
                frame_idx += 1

        # Outro (re-use intro card with final progress)
        for _ in range(outro_frames):
            img = _render_intro_frame(frame_idx / max(1, total_frames - 1))
            proc.stdin.write(img.tobytes())
            frame_idx += 1

        proc.stdin.close()
    except BrokenPipeError:
        pass

    _, stderr_bytes = proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {stderr_bytes.decode(errors='ignore')[-500:]}")

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    duration_s = total_frames / FPS
    print(f"Rendered {out_mp4} | duration={duration_s:.1f}s | frames={total_frames} | size={size_mb:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
