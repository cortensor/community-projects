"""Render a 1080p @ 30fps studio demo video for PreMortemMinion from real project data."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import subprocess
import time
from typing import Any

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT_DIR = Path(__file__).resolve().parents[1]
TIMELINE_PATH = ROOT_DIR / "demo_video" / "audio" / "timeline.json"
MASTER_WAV = ROOT_DIR / "demo_video" / "audio" / "narration_master.wav"
OUTPUT_MP4 = ROOT_DIR / "demo_video" / "premortem_demo.mp4"

WIDTH = 1920
HEIGHT = 1080
FPS = 30

# Window geometry leaves bottom 110px clear for lower-third captions
WIN_X, WIN_Y, WIN_W, WIN_H = 80, 34, 1760, 932
SIDEBAR_W = 270
CONTENT_X = WIN_X + SIDEBAR_W
CONTENT_Y = WIN_Y + 90
CONTENT_W = WIN_W - SIDEBAR_W
CONTENT_H = WIN_H - 90

SF_FONT_PATH = "/System/Library/Fonts/SFNS.ttf"
MONO_FONT_PATH = "/System/Library/Fonts/SFNSMono.ttf"
HELV_FONT_PATH = "/System/Library/Fonts/HelveticaNeue.ttc"


def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.truetype(HELV_FONT_PATH, size)


FONT_HERO = _load_font(SF_FONT_PATH, 74)
FONT_H1 = _load_font(SF_FONT_PATH, 36)
FONT_H2 = _load_font(SF_FONT_PATH, 26)
FONT_UI_BOLD = _load_font(SF_FONT_PATH, 20)
FONT_UI = _load_font(SF_FONT_PATH, 18)
FONT_UI_SM = _load_font(SF_FONT_PATH, 15)
FONT_MONO = _load_font(MONO_FONT_PATH, 18)
FONT_MONO_SM = _load_font(MONO_FONT_PATH, 16)
FONT_MONO_LG = _load_font(MONO_FONT_PATH, 20)
FONT_CAPTION = _load_font(SF_FONT_PATH, 26)


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _ease_in_out_cubic(t: float) -> float:
    t = _clamp(t)
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def _ease_out_cubic(t: float) -> float:
    t = _clamp(t)
    return 1.0 - (1.0 - t) ** 3


def _bezier_point(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    t: float,
) -> tuple[float, float]:
    u = 1.0 - t
    x = (u**3) * p0[0] + 3 * (u**2) * t * p1[0] + 3 * u * (t**2) * p2[0] + (t**3) * p3[0]
    y = (u**3) * p0[1] + 3 * (u**2) * t * p1[1] + 3 * u * (t**2) * p2[1] + (t**3) * p3[1]
    return x, y


def _build_studio_backdrop() -> Image.Image:
    """Create cached 1920x1080 dark studio gradient with subtle cyan/indigo glow."""
    bg = Image.new("RGB", (WIDTH, HEIGHT), (8, 12, 22))
    draw = ImageDraw.Draw(bg)
    for y in range(HEIGHT):
        ratio = y / float(HEIGHT)
        r = int(8 + 6 * ratio)
        g = int(12 + 8 * ratio)
        b = int(22 + 14 * ratio)
        draw.line([(0, y), (WIDTH, y)], fill=(r, g, b))

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([180, -140, 1140, 720], fill=(37, 99, 235, 36))
    gd.ellipse([960, 260, 1880, 1120], fill=(14, 165, 233, 30))
    glow = glow.filter(ImageFilter.GaussianBlur(95))
    composed = Image.alpha_composite(bg.convert("RGBA"), glow)
    return composed.convert("RGB")


def _build_cursor_sprite() -> Image.Image:
    """Supersampled crisp macOS-style pointer arrow with white border & drop shadow."""
    scale = 2
    w, h = 42 * scale, 48 * scale
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pts = [
        (6 * scale, 4 * scale),
        (6 * scale, 34 * scale),
        (13 * scale, 27 * scale),
        (19 * scale, 38 * scale),
        (23 * scale, 36 * scale),
        (17 * scale, 25 * scale),
        (27 * scale, 25 * scale),
    ]
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    s_pts = [(x + 2 * scale, y + 3 * scale) for x, y in pts]
    sd.polygon(s_pts, fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(3))
    canvas = Image.alpha_composite(canvas, shadow)

    d = ImageDraw.Draw(canvas)
    d.polygon(pts, fill=(15, 23, 42, 255), outline=(255, 255, 255, 255), width=2 * scale)
    return canvas.resize((42, 48), Image.Resampling.LANCZOS)


def _draw_rounded_panel(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int, int, int],
    radius: int,
    fill: tuple[int, int, int, int] | tuple[int, int, int],
    outline: tuple[int, int, int, int] | tuple[int, int, int] | None = None,
    width: int = 1,
) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def _build_ide_chrome(active_tab: str, active_sidebar: str) -> Image.Image:
    """Pre-render static IDE window chrome (titlebar, sidebar, tab bar) as RGBA."""
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    _draw_rounded_panel(
        sd,
        (WIN_X - 8, WIN_Y + 8, WIN_X + WIN_W + 8, WIN_Y + WIN_H + 18),
        radius=20,
        fill=(0, 0, 0, 175),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    layer = Image.alpha_composite(layer, shadow)

    d = ImageDraw.Draw(layer)
    # Main window body
    _draw_rounded_panel(
        d,
        (WIN_X, WIN_Y, WIN_X + WIN_W, WIN_Y + WIN_H),
        radius=16,
        fill=(15, 20, 32, 248),
        outline=(51, 65, 85, 210),
        width=2,
    )
    # Title bar
    _draw_rounded_panel(
        d,
        (WIN_X, WIN_Y, WIN_X + WIN_W, WIN_Y + 48),
        radius=16,
        fill=(22, 29, 46, 255),
    )
    d.rectangle([WIN_X, WIN_Y + 32, WIN_X + WIN_W, WIN_Y + 48], fill=(22, 29, 46, 255))
    d.line([(WIN_X, WIN_Y + 48), (WIN_X + WIN_W, WIN_Y + 48)], fill=(45, 58, 82, 255), width=1)

    # Traffic lights
    for idx, color in enumerate(((255, 95, 86, 255), (255, 189, 46, 255), (39, 201, 63, 255))):
        cx = WIN_X + 26 + idx * 24
        cy = WIN_Y + 24
        d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=color)

    # Title label
    title_txt = "premortem-minion  —  OpenMinion 0.1.26"
    d.text((WIN_X + 120, WIN_Y + 14), title_txt, font=FONT_UI_SM, fill=(148, 163, 184, 255))
    _draw_rounded_panel(
        d,
        (WIN_X + WIN_W - 220, WIN_Y + 10, WIN_X + WIN_W - 18, WIN_Y + 38),
        radius=12,
        fill=(16, 185, 129, 34),
        outline=(16, 185, 129, 140),
    )
    d.text((WIN_X + WIN_W - 205, WIN_Y + 15), "●  SDK v0.1.26 LIVE", font=FONT_UI_SM, fill=(52, 211, 153, 255))

    # Sidebar
    d.rectangle(
        [WIN_X + 1, WIN_Y + 49, WIN_X + SIDEBAR_W, WIN_Y + WIN_H - 2],
        fill=(12, 16, 26, 255),
    )
    d.line(
        [(WIN_X + SIDEBAR_W, WIN_Y + 49), (WIN_X + SIDEBAR_W, WIN_Y + WIN_H)],
        fill=(45, 58, 82, 255),
        width=1,
    )
    d.text((WIN_X + 20, WIN_Y + 66), "EXPLORER", font=FONT_UI_SM, fill=(100, 116, 139, 255))

    tree_items = [
        ("▾  premortem-minion", False, 0),
        ("  ▾  src/premortem_minion", False, 0),
        ("    billing_api.py", active_sidebar == "billing_api.py", 1),
        ("    swarm.py", False, 1),
        ("    security.py", False, 1),
        ("    tools.py", False, 1),
        ("  ▾  demo_output", False, 0),
        ("    PREMORTEM_REPORT.md", active_sidebar == "PREMORTEM_REPORT.md", 1),
        ("    SDK_STRESS_DOSSIER.json", False, 1),
        ("  SDK_FINDINGS.md", active_sidebar == "SDK_FINDINGS.md", 0),
        ("  tests/test_swarm_e2e.py", active_sidebar == "tests", 1),
    ]
    ty = WIN_Y + 102
    for label, selected, indent in tree_items:
        if selected:
            _draw_rounded_panel(
                d,
                (WIN_X + 10, ty - 4, WIN_X + SIDEBAR_W - 10, ty + 26),
                radius=6,
                fill=(56, 189, 248, 42),
                outline=(56, 189, 248, 120),
            )
            fg = (224, 242, 254, 255)
        else:
            fg = (148, 163, 184, 255) if indent else (203, 213, 225, 255)
        d.text((WIN_X + 18, ty), label, font=FONT_UI_SM, fill=fg)
        ty += 34

    # Tab bar
    d.rectangle([CONTENT_X + 1, WIN_Y + 49, WIN_X + WIN_W - 2, WIN_Y + 90], fill=(18, 24, 38, 255))
    d.line([(CONTENT_X, WIN_Y + 90), (WIN_X + WIN_W, WIN_Y + 90)], fill=(45, 58, 82, 255), width=1)

    tabs = [
        ("billing_api.py", 175),
        ("PREMORTEM_REPORT.md", 230),
        ("SDK_FINDINGS.md", 195),
        ("Terminal", 140),
    ]
    tx = CONTENT_X + 12
    for tname, tw in tabs:
        is_active = tname == active_tab
        fill = (15, 20, 32, 255) if is_active else (24, 32, 50, 200)
        outline = (56, 189, 248, 190) if is_active else (45, 58, 82, 140)
        _draw_rounded_panel(d, (tx, WIN_Y + 55, tx + tw, WIN_Y + 89), radius=8, fill=fill, outline=outline)
        if is_active:
            d.rectangle([tx + 8, WIN_Y + 55, tx + tw - 8, WIN_Y + 58], fill=(56, 189, 248, 255))
        fg = (241, 245, 249, 255) if is_active else (148, 163, 184, 255)
        d.text((tx + 16, WIN_Y + 63), tname, font=FONT_UI_SM, fill=fg)
        tx += tw + 10

    return layer


def _tab_center(tab_name: str) -> tuple[float, float]:
    tabs = [
        ("billing_api.py", 175),
        ("PREMORTEM_REPORT.md", 230),
        ("SDK_FINDINGS.md", 195),
        ("Terminal", 140),
    ]
    tx = CONTENT_X + 12
    for name, tw in tabs:
        if name == tab_name:
            return tx + tw / 2.0, WIN_Y + 72.0
        tx += tw + 10
    return CONTENT_X + 100.0, WIN_Y + 72.0


def _build_billing_code_canvas() -> tuple[Image.Image, dict[str, int]]:
    """Pre-render syntax-highlighted billing_api.py lines 85..220."""
    src_path = ROOT_DIR / "src" / "premortem_minion" / "demo_target" / "billing_api.py"
    all_lines = src_path.read_text(encoding="utf-8").splitlines()
    start_ln = 85
    end_ln = 225
    slice_lines = all_lines[start_ln - 1 : end_ln]

    line_h = 28
    canvas_h = len(slice_lines) * line_h + 100
    canvas = Image.new("RGBA", (CONTENT_W, canvas_h), (15, 20, 32, 255))
    d = ImageDraw.Draw(canvas)

    bug_y: dict[str, int] = {}
    for idx, line in enumerate(slice_lines):
        ln_num = start_ln + idx
        y = 26 + idx * line_h
        is_bug_comment = "# BUG " in line
        if is_bug_comment:
            for btag in ("BUG 1", "BUG 2", "BUG 3", "BUG 4"):
                if btag in line:
                    bug_y[btag] = y
            d.rectangle([0, y - 3, CONTENT_W, y + line_h - 3], fill=(245, 158, 11, 34))
            d.rectangle([0, y - 3, 5, y + line_h - 3], fill=(245, 158, 11, 255))

        d.text((20, y), f"{ln_num:>3}", font=FONT_MONO_SM, fill=(71, 85, 105, 255))
        stripped = line.lstrip()
        if stripped.startswith("#"):
            color = (251, 191, 36, 255) if is_bug_comment else (100, 116, 139, 255)
        elif stripped.startswith(("def ", "if ", "return ", "try:", "except ")):
            color = (125, 211, 252, 255)
        elif "time.sleep" in line or "processed_keys" in line or "/ total_qty" in line:
            color = (248, 113, 113, 255)
        else:
            color = (226, 232, 240, 255)
        d.text((74, y), line[:105], font=FONT_MONO_SM, fill=color)

    return canvas, bug_y


def _build_markdown_canvas(md_path: Path, title_accent: tuple[int, int, int, int]) -> Image.Image:
    """Pre-render clean readable Markdown view for PREMORTEM_REPORT.md or SDK_FINDINGS.md."""
    raw_lines = md_path.read_text(encoding="utf-8").splitlines()
    # Filter horizontal rules and empty extra spacing cleanly
    rendered_items: list[tuple[str, str]] = []
    for raw in raw_lines:
        s = raw.strip()
        if s == "---":
            rendered_items.append(("hr", ""))
        elif s.startswith("# "):
            rendered_items.append(("h1", s[2:]))
        elif s.startswith("## "):
            rendered_items.append(("h2", s[3:]))
        elif s.startswith("### "):
            rendered_items.append(("h3", s[4:]))
        elif s.startswith("| :---"):
            continue
        elif s.startswith("|"):
            rendered_items.append(("table_row", s))
        elif s.startswith(("- ", "* ")):
            rendered_items.append(("bullet", "•  " + s[2:].replace("**", "")))
        elif s:
            rendered_items.append(("body", s.replace("**", "")))
        else:
            rendered_items.append(("space", ""))

    canvas_h = max(1400, len(rendered_items) * 34 + 140)
    canvas = Image.new("RGBA", (CONTENT_W, canvas_h), (15, 20, 32, 255))
    d = ImageDraw.Draw(canvas)

    y = 32
    for kind, text in rendered_items:
        if kind == "space":
            y += 10
        elif kind == "hr":
            d.line([(40, y + 6), (CONTENT_W - 60, y + 6)], fill=(45, 58, 82, 200), width=1)
            y += 18
        elif kind == "h1":
            d.text((40, y), text[:82], font=FONT_H1, fill=title_accent)
            y += 52
        elif kind == "h2":
            d.text((40, y), text[:88], font=FONT_H2, fill=(56, 189, 248, 255))
            y += 40
        elif kind == "h3":
            d.text((40, y), text[:92], font=FONT_UI_BOLD, fill=(167, 139, 250, 255))
            y += 32
        elif kind == "table_row":
            cells = [c.strip().replace("**", "").replace("`", "") for c in text.strip("|").split("|")]
            is_header = cells and cells[0] in {"Scenario ID", "Building Block"}
            row_bg = (30, 41, 59, 220) if is_header else (20, 27, 45, 190)
            _draw_rounded_panel(d, (40, y - 4, CONTENT_W - 50, y + 30), radius=6, fill=row_bg)
            cols = len(cells)
            col_w = (CONTENT_W - 110) // max(1, cols)
            for ci, cell in enumerate(cells):
                cx = 52 + ci * col_w
                col_color = (241, 245, 249, 255) if is_header else (203, 213, 225, 255)
                if "EXPLOITED" in cell or "GAP" in cell:
                    col_color = (248, 113, 113, 255)
                elif "FIXED" in cell or cell == "PASS":
                    col_color = (52, 211, 153, 255)
                elif "WORKAROUND" in cell:
                    col_color = (251, 191, 36, 255)
                max_chars = max(14, col_w // 10)
                d.text((cx, y + 3), cell[:max_chars], font=FONT_UI_SM, fill=col_color)
            y += 38
        elif kind == "bullet":
            clean = text.replace("`", "")
            # Wrap nicely to ~108 chars
            for line_part in _wrap_text(clean, 108):
                d.text((52, y), line_part, font=FONT_UI, fill=(226, 232, 240, 255))
                y += 28
        else:
            clean = text.replace("`", "")
            if "4 vulnerabilities exploited -> 0 remaining after patch" in clean:
                _draw_rounded_panel(
                    d,
                    (40, y - 6, CONTENT_W - 50, y + 38),
                    radius=10,
                    fill=(13, 46, 42, 255),
                    outline=(52, 211, 153, 210),
                    width=2,
                )
                d.text((58, y + 4), clean, font=FONT_UI_BOLD, fill=(52, 211, 153, 255))
                y += 50
            else:
                for line_part in _wrap_text(clean, 112):
                    d.text((40, y), line_part, font=FONT_UI, fill=(203, 213, 225, 255))
                    y += 28

    return canvas.crop((0, 0, CONTENT_W, min(canvas_h, y + 80)))


def _wrap_text(text: str, max_chars: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for w in words:
        if cur and cur_len + 1 + len(w) > max_chars:
            lines.append(" ".join(cur))
            cur = [w]
            cur_len = len(w)
        else:
            cur.append(w)
            cur_len += (1 if cur_len else 0) + len(w)
    if cur:
        lines.append(" ".join(cur))
    return lines or [""]


def _render_intro_scene(
    backdrop_rgba: Image.Image, t: float, beat_map: dict[str, dict[str, Any]]
) -> Image.Image:
    """Scene 1 (0 -> ~20.8s): Dark studio intro + animated 4-minion pipeline."""
    frame = backdrop_rgba.copy()
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    # Top pill (centered)
    pill_alpha = int(255 * _ease_out_cubic(t / 0.8))
    pill_text = "OPENMINION 0.1.26  •  CHAOS ENGINEERING SWARM"
    _draw_rounded_panel(
        d,
        (650, 148, 1270, 196),
        radius=24,
        fill=(14, 30, 58, int(210 * (pill_alpha / 255.0))),
        outline=(56, 189, 248, int(200 * (pill_alpha / 255.0))),
        width=2,
    )
    pt_w = int(d.textlength(pill_text, font=FONT_UI_SM))
    d.text(((WIDTH - pt_w) // 2, 162), pill_text, font=FONT_UI_SM, fill=(125, 211, 252, pill_alpha))

    # Centered Hero title & subtitle
    hero = "PreMortemMinion"
    hero_w = int(d.textlength(hero, font=FONT_HERO))
    d.text(((WIDTH - hero_w) // 2, 230), hero, font=FONT_HERO, fill=(248, 250, 252, 255))

    sub = "Adversarial Chaos-Engineering Swarm That Breaks Your App Before Production Does"
    sub_w = int(d.textlength(sub, font=FONT_H2))
    d.text(((WIDTH - sub_w) // 2, 328), sub, font=FONT_H2, fill=(148, 163, 184, 255))

    # 4-Minion Pipeline cards lighting up sequentially in beat_02
    b2 = beat_map["beat_02"]
    b2_start = b2["start_sec"]
    b2_dur = float(b2["duration_sec"])
    stagger = min(1.6, max(0.6, (b2_dur - 1.0) / 4.0))
    nodes = [
        ("1. SaboteurMinion", "READ_ONLY Scope", "Maps 4 failure scenarios", (56, 189, 248)),
        ("2. BreakerMinion", "ApprovalGate Gated", "Fires live fault + race bursts", (248, 113, 113)),
        ("3. SurgeonMinion", "MemoryBundle + AST", "Writes minimal validated fix", (251, 191, 36)),
        ("4. ReVerifySubagent", "openminion.subagent", "Proves 0/4 bugs remaining", (52, 211, 153)),
    ]

    card_w, card_h = 355, 224
    start_x = 190
    gap = 40
    card_y = 445
    for idx, (title, badge, desc, rgb) in enumerate(nodes):
        cx = start_x + idx * (card_w + gap)
        reveal_t = b2_start + idx * stagger
        active = _clamp((t - reveal_t) / 0.7) if t >= b2_start - 0.5 else 0.18
        alpha = int(95 + 160 * active)
        _draw_rounded_panel(
            d,
            (cx, card_y, cx + card_w, card_y + card_h),
            radius=16,
            fill=(15, 23, 42, 235),
            outline=(*rgb, alpha),
            width=2 if active > 0.6 else 1,
        )
        d.text((cx + 24, card_y + 28), title, font=FONT_H2, fill=(248, 250, 252, alpha))
        _draw_rounded_panel(
            d,
            (cx + 24, card_y + 78, cx + 252, card_y + 114),
            radius=10,
            fill=(22, 33, 56, 235),
            outline=(*rgb, alpha),
            width=1,
        )
        d.text((cx + 38, card_y + 86), badge, font=FONT_UI_SM, fill=(*rgb, alpha))
        d.text((cx + 24, card_y + 144), desc, font=FONT_UI, fill=(203, 213, 225, alpha))

        if idx < 3:
            ax = cx + card_w + 8
            ay = card_y + card_h // 2
            d.line([(ax, ay), (ax + gap - 16, ay)], fill=(100, 116, 139, alpha), width=3)

    return Image.alpha_composite(frame, overlay)


def _render_outro_scene(backdrop_rgba: Image.Image, t: float, outro_start: float) -> Image.Image:
    frame = backdrop_rgba.copy()
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    alpha = int(255 * _ease_out_cubic((t - outro_start) / 0.8))
    _draw_rounded_panel(
        d,
        (400, 240, 1520, 720),
        radius=24,
        fill=(15, 23, 42, int(235 * (alpha / 255.0))),
        outline=(56, 189, 248, int(190 * (alpha / 255.0))),
        width=2,
    )
    hero = "PreMortemMinion"
    hero_w = int(d.textlength(hero, font=FONT_HERO))
    d.text(((WIDTH - hero_w) // 2, 298), hero, font=FONT_HERO, fill=(248, 250, 252, alpha))

    sub = "Break Your Service Before Production Does."
    sub_w = int(d.textlength(sub, font=FONT_H1))
    d.text(((WIDTH - sub_w) // 2, 405), sub, font=FONT_H1, fill=(56, 189, 248, alpha))

    badges = [
        ("OpenMinion 0.1.26 SDK", (52, 211, 153)),
        ("4/4 Exploited -> 0/4 Remaining", (56, 189, 248)),
        ("7 Code-Cited SDK Findings", (167, 139, 250)),
    ]
    bx = 475
    for label, rgb in badges:
        bw = 310
        _draw_rounded_panel(
            d,
            (bx, 505, bx + bw, 555),
            radius=14,
            fill=(20, 30, 52, int(235 * (alpha / 255.0))),
            outline=(*rgb, alpha),
        )
        lw = int(d.textlength(label, font=FONT_UI))
        d.text((bx + (bw - lw) // 2, 519), label, font=FONT_UI, fill=(*rgb, alpha))
        bx += bw + 25

    repo_txt = "github.com/ayodejierioluwa/premortem-minion"
    rw = int(d.textlength(repo_txt, font=FONT_MONO_LG))
    d.text(((WIDTH - rw) // 2, 620), repo_txt, font=FONT_MONO_LG, fill=(148, 163, 184, alpha))
    return Image.alpha_composite(frame, overlay)


def _render_terminal_demo_view(local_t: float, beat_map: dict[str, dict[str, Any]], global_t: float) -> Image.Image:
    """Render live terminal execution of `premortem_minion demo` + Rich scorecard."""
    view = Image.new("RGBA", (CONTENT_W, CONTENT_H), (12, 16, 26, 255))
    d = ImageDraw.Draw(view)

    cmd = ".venv/bin/python -m premortem_minion demo --auto-approve-sandbox --output-dir ./demo_output"
    b5_start = beat_map["beat_05"]["start_sec"]
    type_progress = _clamp((global_t - (b5_start + 0.6)) / 3.8)
    typed_chars = int(len(cmd) * type_progress)
    shown_cmd = cmd[:typed_chars]
    cursor_char = "█" if int(global_t * 2.5) % 2 == 0 and type_progress < 1.0 else ""

    d.text((34, 28), "macbook@studio premortem-minion %", font=FONT_MONO, fill=(52, 211, 153, 255))
    d.text((405, 28), shown_cmd + cursor_char, font=FONT_MONO, fill=(241, 245, 249, 255))

    y = 74
    phases = [
        (beat_map["beat_06"]["start_sec"], "[Phase 1] SaboteurMinion (READ_ONLY)   -> Inspected billing_api.py -> Mapped 4 attack scenarios", (56, 189, 248, 255)),
        (beat_map["beat_07"]["start_sec"], "[Phase 2] BreakerMinion  (ApprovalGate GRANTED) -> Fired 4 fault + race bursts -> 4/4 EXPLOITED", (248, 113, 113, 255)),
        (beat_map["beat_08"]["start_sec"], "[Phase 3] SurgeonMinion  (MemoryBundle + ast.parse) -> Patched 4 bugs -> Delegated to ReVerifyBreakerSubagent", (251, 191, 36, 255)),
        (beat_map["beat_08"]["end_sec"] - 1.4, "[Phase 4] ReVerifyBreakerSubagent (openminion.subagent) -> Re-ran 4 attacks -> 0/4 remaining", (52, 211, 153, 255)),
    ]
    for ts, line, col in phases:
        if global_t >= ts:
            d.text((34, y), line, font=FONT_MONO_SM, fill=col)
            y += 34

    # Show Rich Scorecard Panel once Phase 4 completes (around beat_09)
    b9_start = beat_map["beat_09"]["start_sec"]
    b9_dur = float(beat_map["beat_09"]["duration_sec"])
    race_hl_t = b9_start + min(3.0, b9_dur * 0.45)
    if global_t >= b9_start - 0.6:
        py = y + 18
        _draw_rounded_panel(
            d,
            (34, py, CONTENT_W - 44, py + 126),
            radius=12,
            fill=(15, 23, 42, 255),
            outline=(56, 189, 248, 200),
            width=2,
        )
        d.rectangle([465, py - 14, 715, py + 12], fill=(12, 16, 26, 255))
        d.text((480, py - 11), " Chaos Pre-Mortem Complete ", font=FONT_UI_SM, fill=(125, 211, 252, 255))
        d.text((62, py + 20), "PreMortemMinion  |  Run pm_0b4bf8ee46", font=FONT_MONO_LG, fill=(56, 189, 248, 255))
        d.text(
            (62, py + 52),
            "OpenMinion SDK 0.1.26  •  Provider deterministic  •  Transport in-process",
            font=FONT_MONO_SM,
            fill=(203, 213, 225, 255),
        )
        d.text((62, py + 84), "Scorecard:", font=FONT_MONO_LG, fill=(248, 250, 252, 255))
        d.text((195, py + 84), "4 vulnerabilities exploited", font=FONT_MONO_LG, fill=(248, 113, 113, 255))
        d.text((535, py + 84), "->  0 remaining after patch", font=FONT_MONO_LG, fill=(52, 211, 153, 255))

        # 4-row Rich table
        ty = py + 150
        _draw_rounded_panel(d, (34, ty, CONTENT_W - 44, ty + 42), radius=8, fill=(30, 41, 59, 255))
        headers = [("Scenario", 54), ("Endpoint", 460), ("Before Patch", 790), ("After Patch", 1110)]
        for htxt, hx in headers:
            d.text((hx, ty + 10), htxt, font=FONT_UI_BOLD, fill=(241, 245, 249, 255))

        rows = [
            ("Empty Cart Division-by-Zero Crash", "POST /orders/quote", "EXPLOITED [500]", "FIXED [400]"),
            ("Malformed Null Webhook Data Crash", "POST /webhooks/payment", "EXPLOITED [500]", "FIXED [400]"),
            ("Negative Refund Balance Manipulation", "POST /refunds", "EXPLOITED [200]", "FIXED [400]"),
            ("Concurrent Replay Double-Charge Race", "POST /charges", "EXPLOITED [200, 200, 200]", "FIXED [409, 409, 200]"),
        ]
        ry = ty + 52
        for ridx, (sc, ep, bef, aft) in enumerate(rows):
            is_race = ridx == 3 and global_t >= race_hl_t
            row_fill = (13, 46, 42, 255) if is_race else (18, 24, 38, 255)
            row_out = (52, 211, 153, 220) if is_race else (45, 58, 82, 120)
            _draw_rounded_panel(d, (34, ry, CONTENT_W - 44, ry + 48), radius=8, fill=row_fill, outline=row_out, width=2 if is_race else 1)
            d.text((54, ry + 13), sc, font=FONT_UI, fill=(226, 232, 240, 255))
            d.text((460, ry + 13), ep, font=FONT_MONO_SM, fill=(148, 163, 184, 255))
            d.text((790, ry + 13), bef, font=FONT_MONO_SM, fill=(248, 113, 113, 255))
            d.text((1110, ry + 13), aft, font=FONT_MONO_SM, fill=(52, 211, 153, 255))
            ry += 56

        # Telemetry & output footer
        d.text(
            (34, ry + 18),
            "Telemetry: tools=10 | approvals=8/0 | memory_ops=3 | subagent_handoffs=2 | sdk_findings=7",
            font=FONT_MONO_SM,
            fill=(125, 211, 252, 255),
        )
        d.text((34, ry + 48), "Report:  ./demo_output/PREMORTEM_REPORT.md", font=FONT_MONO_SM, fill=(148, 163, 184, 255))
        d.text((34, ry + 76), "Dossier: ./demo_output/SDK_STRESS_DOSSIER.json", font=FONT_MONO_SM, fill=(148, 163, 184, 255))

    return view


def _render_terminal_pytest_view(beat_map: dict[str, dict[str, Any]], global_t: float) -> Image.Image:
    """Render real pytest -v tests execution output."""
    view = Image.new("RGBA", (CONTENT_W, CONTENT_H), (12, 16, 26, 255))
    d = ImageDraw.Draw(view)

    b14_start = beat_map["beat_14"]["start_sec"]
    b14_dur = float(beat_map["beat_14"]["duration_sec"])
    b14_end = float(beat_map["beat_14"]["end_sec"])
    cmd = ".venv/bin/pytest -v tests"
    type_prog = _clamp((global_t - b14_start) / 1.2)
    shown_cmd = cmd[: int(len(cmd) * type_prog)]
    cursor_char = "█" if int(global_t * 2.5) % 2 == 0 and type_prog < 1.0 else ""

    d.text((34, 28), "macbook@studio premortem-minion %", font=FONT_MONO, fill=(52, 211, 153, 255))
    d.text((405, 28), shown_cmd + cursor_char, font=FONT_MONO, fill=(241, 245, 249, 255))

    test_lines = [
        "tests/test_demo_target.py::test_unpatched_demo_target_reproduces_all_four_bugs",
        "tests/test_demo_target.py::test_patched_demo_target_resolves_all_four_bugs",
        "tests/test_security.py::test_sandbox_rejects_traversal_absolute_prefix_and_symlinks",
        "tests/test_security.py::test_ssrf_guard_allows_only_loopback_http",
        "tests/test_security.py::test_approval_gate_is_fail_closed_on_default_false_and_exception",
        "tests/test_security.py::test_secret_redaction_strips_tokens_and_env_vars",
        "tests/test_security.py::test_demo_target_loopback_only_and_security_headers",
        "tests/test_swarm_e2e.py::test_e2e_swarm_breaks_patches_and_reverifies_demo_target",
        "tests/test_swarm_e2e.py::test_e2e_swarm_fails_closed_when_approval_denied",
    ]
    y = 92
    step = min(0.42, max(0.25, (b14_dur - 2.6) / len(test_lines)))
    banner_t = min(b14_end - 1.2, b14_start + 1.7 + len(test_lines) * step + 0.3)
    if global_t >= b14_start + 1.4:
        d.text((34, y), "============================= test session starts ==============================", font=FONT_MONO_SM, fill=(148, 163, 184, 255))
        y += 32
        d.text((34, y), "collected 9 items", font=FONT_MONO_SM, fill=(203, 213, 225, 255))
        y += 42
        for idx, tname in enumerate(test_lines):
            appear_t = b14_start + 1.7 + idx * step
            if global_t >= appear_t:
                pct = int(((idx + 1) / len(test_lines)) * 100)
                d.text((34, y), f"{tname[:84]:<86}", font=FONT_MONO_SM, fill=(226, 232, 240, 255))
                d.text((1030, y), f"PASSED [{pct:3d}%]", font=FONT_MONO_SM, fill=(52, 211, 153, 255))
                y += 40

        if global_t >= banner_t:
            y += 28
            _draw_rounded_panel(
                d,
                (34, y, CONTENT_W - 44, y + 66),
                radius=12,
                fill=(13, 46, 42, 255),
                outline=(52, 211, 153, 220),
                width=2,
            )
            d.text(
                (290, y + 20),
                "============================== 9 passed in 12.07s ==============================",
                font=FONT_MONO_LG,
                fill=(52, 211, 153, 255),
            )

    return view


def _compute_cursor_and_clicks(
    t: float,
    beat_map: dict[str, dict[str, Any]],
) -> tuple[float, float, list[tuple[float, float, float]]]:
    """Return smooth Bezier mouse (x, y) and active click ripples [(x, y, age)]."""
    b3 = beat_map["beat_03"]["start_sec"]
    b4 = beat_map["beat_04"]["start_sec"]
    b5 = beat_map["beat_05"]["start_sec"]
    b9 = beat_map["beat_09"]["start_sec"]
    b10 = beat_map["beat_10"]["start_sec"]
    b12 = beat_map["beat_12"]["start_sec"]
    b14 = beat_map["beat_14"]["start_sec"]

    tab_bill = _tab_center("billing_api.py")
    tab_rep = _tab_center("PREMORTEM_REPORT.md")
    tab_sdk = _tab_center("SDK_FINDINGS.md")
    tab_term = _tab_center("Terminal")

    waypoints: list[tuple[float, float, float, bool]] = [
        (0.0, 960.0, 540.0, False),
        (b3 - 0.3, tab_bill[0], tab_bill[1], True),
        (b3 + 2.5, 920.0, 390.0, False),
        (b4 + 2.0, 1080.0, 560.0, False),
        (b4 + 7.0, 1020.0, 620.0, False),
        (b5 - 0.3, tab_term[0], tab_term[1], True),
        (b5 + 1.2, 760.0, 210.0, True),
        (b9 + 2.0, 1180.0, 680.0, False),
        (b9 + 6.0, 1260.0, 695.0, False),
        (b10 - 0.3, tab_rep[0], tab_rep[1], True),
        (b10 + 3.0, 960.0, 460.0, False),
        (b12 - 0.3, tab_sdk[0], tab_sdk[1], True),
        (b12 + 3.5, 940.0, 420.0, False),
        (b14 - 0.3, tab_term[0], tab_term[1], True),
        (b14 + 7.0, 1100.0, 610.0, False),
    ]

    cx, cy = waypoints[-1][1], waypoints[-1][2]
    for idx in range(len(waypoints) - 1):
        t0, x0, y0, _ = waypoints[idx]
        t1, x1, y1, _ = waypoints[idx + 1]
        if t0 <= t <= t1:
            span = max(0.01, t1 - t0)
            move_dur = min(1.35, span * 0.72)
            raw_u = _clamp((t - t0) / move_dur)
            u = _ease_in_out_cubic(raw_u)
            dx, dy = x1 - x0, y1 - y0
            # Subtle perpendicular Bezier arc for organic human movement
            arc = 0.14 if (idx % 2 == 0) else -0.14
            p1 = (x0 + dx * 0.33 - dy * arc, y0 + dy * 0.33 + dx * arc)
            p2 = (x0 + dx * 0.72 + dy * (arc * 0.5), y0 + dy * 0.72 - dx * (arc * 0.5))
            cx, cy = _bezier_point((x0, y0), p1, p2, (x1, y1), u)
            break

    # Subtle human micro-drift when idle
    cx += math.sin(t * 1.9) * 3.0
    cy += math.cos(t * 1.4) * 2.5

    ripples: list[tuple[float, float, float]] = []
    for wt, wx, wy, clicked in waypoints:
        if clicked and wt <= t <= wt + 0.55:
            ripples.append((wx, wy, t - wt))
    return cx, cy, ripples


def _draw_captions(frame: Image.Image, t: float, words: list[dict[str, Any]]) -> None:
    """Render clean synced word-highlighted lower-third captions at bottom margin."""
    active_idx = None
    for idx, w in enumerate(words):
        if w["start"] - 0.05 <= t <= w["end"] + 0.25:
            active_idx = idx
            break
    if active_idx is None:
        return

    chunk_size = 7
    chunk_start = (active_idx // chunk_size) * chunk_size
    chunk = words[chunk_start : chunk_start + chunk_size]
    if not chunk:
        return

    d = ImageDraw.Draw(frame)
    # Measure chunk width
    space_w = 10
    word_widths = [int(d.textlength(str(w["word"]), font=FONT_CAPTION)) for w in chunk]
    total_w = sum(word_widths) + space_w * (len(chunk) - 1)
    pill_w = total_w + 56
    pill_h = 54
    px = (WIDTH - pill_w) // 2
    py = 994

    _draw_rounded_panel(
        d,
        (px, py, px + pill_w, py + pill_h),
        radius=20,
        fill=(10, 15, 28, 232),
        outline=(56, 189, 248, 120),
        width=1,
    )
    wx = px + 28
    for idx, w in enumerate(chunk):
        global_i = chunk_start + idx
        is_spoken = global_i == active_idx
        is_past = global_i < active_idx
        color = (56, 189, 248, 255) if is_spoken else ((241, 245, 249, 255) if is_past else (148, 163, 184, 255))
        d.text((wx, py + 12), str(w["word"]), font=FONT_CAPTION, fill=color)
        wx += word_widths[idx] + space_w


def _apply_camera_zoom(frame: Image.Image, zoom: float, focus_x: float, focus_y: float) -> Image.Image:
    if zoom <= 1.001:
        return frame
    crop_w = int(WIDTH / zoom)
    crop_h = int(HEIGHT / zoom)
    left = int(_clamp(focus_x - crop_w / 2.0, 0, WIDTH - crop_w))
    top = int(_clamp(focus_y - crop_h / 2.0, 0, HEIGHT - crop_h))
    cropped = frame.crop((left, top, left + crop_w, top + crop_h))
    return cropped.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR)


def main() -> None:
    started = time.perf_counter()
    timeline = json.loads(TIMELINE_PATH.read_text(encoding="utf-8"))
    total_dur = float(timeline["total_duration_sec"])
    beats = timeline["beats"]
    beat_map = {b["beat_id"]: b for b in beats}
    words = timeline["words"]

    backdrop = _build_studio_backdrop()
    backdrop_rgba = backdrop.convert("RGBA")
    cursor_sprite = _build_cursor_sprite()

    chrome_cache = {
        key: Image.alpha_composite(backdrop_rgba, _build_ide_chrome(tab, sb))
        for key, tab, sb in (
            ("billing", "billing_api.py", "billing_api.py"),
            ("report", "PREMORTEM_REPORT.md", "PREMORTEM_REPORT.md"),
            ("findings", "SDK_FINDINGS.md", "SDK_FINDINGS.md"),
            ("terminal_demo", "Terminal", "billing_api.py"),
            ("terminal_tests", "Terminal", "tests"),
        )
    }

    code_canvas, bug_y = _build_billing_code_canvas()
    report_canvas = _build_markdown_canvas(
        ROOT_DIR / "demo_output" / "PREMORTEM_REPORT.md",
        (52, 211, 153, 255),
    )
    findings_canvas = _build_markdown_canvas(
        ROOT_DIR / "SDK_FINDINGS.md",
        (56, 189, 248, 255),
    )

    t_scene2 = beat_map["beat_03"]["start_sec"] - 0.35
    t_scene3 = beat_map["beat_05"]["start_sec"] - 0.35
    t_scene4 = beat_map["beat_10"]["start_sec"] - 0.35
    t_scene5 = beat_map["beat_12"]["start_sec"] - 0.35
    t_scene6_tests = beat_map["beat_14"]["start_sec"] - 0.35
    t_scene6_outro = beat_map["beat_15"]["start_sec"] - 0.25

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    OUTPUT_MP4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-i",
        str(MASTER_WAV),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(OUTPUT_MP4),
    ]

    total_frames = int(math.ceil(total_dur * FPS))
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    b4_start = beat_map["beat_04"]["start_sec"]
    b9_start = beat_map["beat_09"]["start_sec"]
    b9_dur = float(beat_map["beat_09"]["duration_sec"])
    b9_zoom_t = b9_start + min(2.4, b9_dur * 0.4)
    b14_start = beat_map["beat_14"]["start_sec"]
    b14_dur = float(beat_map["beat_14"]["duration_sec"])
    b14_end = float(beat_map["beat_14"]["end_sec"])
    b14_step = min(0.42, max(0.25, (b14_dur - 2.6) / 9.0))
    b14_zoom_t = min(b14_end - 1.0, b14_start + 1.7 + 9 * b14_step + 0.5)

    for frame_idx in range(total_frames):
        t = frame_idx / float(FPS)

        if t < t_scene2:
            frame = _render_intro_scene(backdrop_rgba, t, beat_map)
        elif t >= t_scene6_outro:
            frame = _render_outro_scene(backdrop_rgba, t, t_scene6_outro)
        else:
            zoom = 1.0
            focus_x, focus_y = WIDTH / 2.0, HEIGHT / 2.0

            if t < t_scene3:
                frame = chrome_cache["billing"].copy()
                # Smooth scroll down billing_api.py stopping squarely on Bug 4
                bug4_target_scroll = max(0, min(code_canvas.height - CONTENT_H, bug_y.get("BUG 4", 2200) - 180))
                scroll_u = _ease_in_out_cubic((t - (b4_start - 1.0)) / 8.5)
                scroll_y = int(scroll_u * bug4_target_scroll)
                content_view = code_canvas.crop((0, scroll_y, CONTENT_W, scroll_y + CONTENT_H))
                # Subtle zoom onto Bug 4 during end of beat_04
                if t >= b4_start + 5.0:
                    z_u = _ease_in_out_cubic((t - (b4_start + 5.0)) / 1.8)
                    zoom = 1.0 + 0.11 * z_u
                    focus_x, focus_y = 950.0, 520.0
            elif t < t_scene4:
                frame = chrome_cache["terminal_demo"].copy()
                content_view = _render_terminal_demo_view(t - t_scene3, beat_map, t)
                if t >= b9_zoom_t:
                    z_u = _ease_in_out_cubic((t - b9_zoom_t) / 1.4)
                    if t > t_scene4 - 1.2:
                        z_u *= _clamp((t_scene4 - t) / 1.2)
                    zoom = 1.0 + 0.12 * z_u
                    focus_x, focus_y = 1080.0, 620.0
            elif t < t_scene5:
                frame = chrome_cache["report"].copy()
                max_scroll = max(0, report_canvas.height - CONTENT_H)
                scroll_u = _ease_in_out_cubic((t - (t_scene4 + 2.0)) / max(4.0, (t_scene5 - t_scene4 - 3.5)))
                scroll_y = int(scroll_u * max_scroll)
                content_view = report_canvas.crop((0, scroll_y, CONTENT_W, scroll_y + CONTENT_H))
            elif t < t_scene6_tests:
                frame = chrome_cache["findings"].copy()
                max_scroll = max(0, findings_canvas.height - CONTENT_H)
                scroll_u = _ease_in_out_cubic((t - (t_scene5 + 3.5)) / max(4.0, (t_scene6_tests - t_scene5 - 5.0)))
                scroll_y = int(scroll_u * max_scroll)
                content_view = findings_canvas.crop((0, scroll_y, CONTENT_W, scroll_y + CONTENT_H))
            else:
                frame = chrome_cache["terminal_tests"].copy()
                content_view = _render_terminal_pytest_view(beat_map, t)
                if t >= b14_zoom_t:
                    z_u = _ease_in_out_cubic((t - b14_zoom_t) / 1.0)
                    zoom = 1.0 + 0.10 * z_u
                    focus_x, focus_y = 1040.0, 650.0

            frame.paste(content_view, (CONTENT_X, CONTENT_Y))

            # Cursor + click ripples (only inside IDE scenes)
            cx, cy, ripples = _compute_cursor_and_clicks(t, beat_map)
            if ripples:
                rd = ImageDraw.Draw(frame)
                for rx, ry, age in ripples:
                    rad = 8 + int(age * 68)
                    ralpha = int(220 * (1.0 - age / 0.55))
                    rd.ellipse([rx - rad, ry - rad, rx + rad, ry + rad], outline=(56, 189, 248, ralpha), width=3)

            if zoom > 1.001:
                # Apply camera zoom BEFORE overlaying crisp captions
                frame = _apply_camera_zoom(frame, zoom, focus_x, focus_y)
                # Map cursor into zoomed frame coordinates
                crop_w = WIDTH / zoom
                crop_h = HEIGHT / zoom
                left = _clamp(focus_x - crop_w / 2.0, 0, WIDTH - crop_w)
                top = _clamp(focus_y - crop_h / 2.0, 0, HEIGHT - crop_h)
                cx = (cx - left) * zoom
                cy = (cy - top) * zoom

            frame.alpha_composite(cursor_sprite, dest=(int(cx) - 6, int(cy) - 4))

        _draw_captions(frame, t, words)
        proc.stdin.write(frame.convert("RGB").tobytes())

    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg exited with code {ret}")
    elapsed = time.perf_counter() - started
    print(f"Rendered {total_frames} frames ({total_dur:.2f}s) to {OUTPUT_MP4} in {elapsed:.1f}s")


if __name__ == "__main__":
    main()

