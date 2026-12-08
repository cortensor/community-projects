"""Shared palette, fonts, and Pillow primitives for the ClaimLedger slides."""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
FPS = 24
FADE = 0.65
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
SANS = FONT_DIR / "DejaVuSans.ttf"
BOLD = FONT_DIR / "DejaVuSans-Bold.ttf"
MONO = FONT_DIR / "DejaVuSansMono.ttf"
MONO_BOLD = FONT_DIR / "DejaVuSansMono-Bold.ttf"

PALETTES = {
    "intro": ((11, 18, 38), (20, 35, 68), (85, 229, 184)),
    "problem": ((23, 16, 31), (48, 25, 50), (255, 139, 148)),
    "architecture": ((9, 22, 33), (18, 43, 59), (83, 209, 255)),
    "code": ((14, 18, 31), (28, 35, 57), (165, 180, 255)),
    "approval": ((22, 17, 11), (48, 34, 18), (255, 201, 108)),
    "numeric": ((25, 14, 22), (54, 24, 38), (255, 126, 144)),
    "symptom": ((9, 24, 23), (17, 48, 42), (85, 229, 184)),
    "review": ((22, 14, 25), (49, 24, 52), (204, 145, 255)),
    "limits": ((20, 19, 14), (45, 40, 25), (255, 210, 117)),
    "closing": ((9, 17, 32), (19, 35, 61), (85, 229, 184)),
}

TEXT = (239, 244, 252)
MUTED = (164, 177, 197)
DIM = (104, 121, 146)
CARD = (255, 255, 255, 9)


def font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    path = MONO_BOLD if mono and bold else MONO if mono else BOLD if bold else SANS
    return ImageFont.truetype(str(path), size=size)


FONTS = {
    "kicker": font(23, bold=True),
    "title": font(72, bold=True),
    "title_large": font(150, bold=True),
    "subtitle": font(32),
    "body": font(29),
    "body_bold": font(30, bold=True),
    "mono": font(27, mono=True),
    "mono_large": font(31, mono=True, bold=True),
    "status": font(62, bold=True),
    "confidence": font(86, bold=True),
    "small": font(22),
    "small_mono": font(20, mono=True),
}


def rounded(draw, box, fill, outline=None, radius=20, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def wrap(draw, text, face, width):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            trial = word if not line else line + " " + word
            if draw.textlength(trial, font=face) <= width:
                line = trial
            else:
                if line:
                    lines.append(line)
                line = word
        lines.append(line)
    return lines


def draw_wrapped(draw, text, xy, width, face, fill=TEXT, spacing=10):
    x, y = xy
    for line in wrap(draw, text, face, width):
        draw.text((x, y), line, font=face, fill=fill)
        y += face.size + spacing
    return y


def base(slide):
    bg, glow, accent = PALETTES[slide["tone"]]
    # Upscaled local glow layer avoids per-pixel Python work at full resolution.
    layer = Image.new("RGB", (480, 270), bg)
    pixels = layer.load()
    for y in range(270):
        for x in range(480):
            r1 = math.hypot((x - 392.5) / 262.5, (y - 30) / 212.5)
            r2 = math.hypot((x - 42.5) / 287.5, (y - 245) / 200)
            g1, g2 = max(0.0, 1.0 - r1) ** 2 * 0.48, max(0.0, 1.0 - r2) ** 2 * 0.28
            pixels[x, y] = tuple(min(255, int(bg[i] + glow[i] * g1 + accent[i] * g2 * 0.13)) for i in range(3))
    image = layer.resize((W, H), Image.Resampling.BICUBIC)
    draw = ImageDraw.Draw(image, "RGBA")
    for x in range(80, W, 80):
        draw.line((x, 0, x, H), fill=(255, 255, 255, 5))
    for y in range(60, H, 80):
        draw.line((0, y, W, y), fill=(255, 255, 255, 5))
    draw.line((90, 160, W - 90, 160), fill=(*accent, 75), width=2)
    draw.text((94, 82), slide["kicker"], font=FONTS["kicker"], fill=accent)
    draw.text((W - 115, 82), "LOCAL-FIRST / AUDITABLE", font=FONTS["small_mono"], fill=DIM, anchor="ra")
    draw.line((90, 964, W - 90, 964), fill=(255, 255, 255, 25), width=1)
    draw.text((94, 991), slide["footer"], font=FONTS["small"], fill=MUTED)
    draw.text((W - 94, 991), "ClaimLedger", font=FONTS["small"], fill=MUTED, anchor="ra")
    return image


def bullet_list(draw, items, x, y, width, accent, gap=20, face=None):
    face = face or FONTS["body"]
    for item in items:
        draw.ellipse((x, y + 15, x + 9, y + 24), fill=accent)
        y = draw_wrapped(draw, item, (x + 30, y), width - 30, face) + gap
    return y
