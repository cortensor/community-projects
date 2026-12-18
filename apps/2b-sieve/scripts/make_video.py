"""Render the 2B-Sieve demo video from the recorded run and the CLI output."""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / "demo" / "audio"
ASSETS = ROOT / "demo" / "assets"
SEGMENTS = ROOT / "demo" / "segments"
FRAMES = ROOT / "demo" / "video_frames"
VIDEO = ROOT / "demo" / "2b-sieve-demo.mp4"

W, H = 1920, 1080
CAPTION_TOP = 930
M = 96
INK = (22, 33, 58)
PAPER = (244, 239, 228)
SHEET = (251, 248, 239)
MUTED = (93, 102, 120)
RED = (169, 54, 40)
GREEN = (35, 104, 74)
GOLD = (141, 106, 32)
DARK = (13, 21, 37)
DARK_PANEL = (8, 15, 29)
DARK_LINE = (27, 39, 60)
CREAM = (244, 239, 228)

GEORGIA = "/System/Library/Fonts/Supplemental/Georgia.ttf"
GEORGIA_BOLD = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
# SF Mono carries the rupee glyph that Menlo lacks on this macOS install.
MENLO = "/System/Library/Fonts/SFNSMono.ttf"
HELVETICA = "/System/Library/Fonts/Helvetica.ttc"

SCENES = [
    {
        "id": "s01",
        "kind": "hook",
        "caption": "36 of 40 invoices matched · one wrong-number proposal blocked",
    },
    {
        "id": "s02",
        "kind": "problem",
        "caption": "Rigid ₹1 tolerance and loose allocation are both real failures",
    },
    {
        "id": "s03",
        "kind": "terminal",
        "caption": "32 exact locked in Python · 5 candidate rows sent to qwen2.5:3b",
    },
    {
        "id": "s04",
        "kind": "report",
        "caption": "4 accepted by code · 1 rejected · one approval batch",
    },
    {
        "id": "s05",
        "kind": "trap",
        "caption": "7777 ≠ 7771 · same GSTIN, date and ₹1,800 tax · blocked",
    },
    {
        "id": "s06",
        "kind": "reviewed",
        "caption": "2 aliases + 2 rounding rows · unattended allow recorded",
    },
    {
        "id": "s07",
        "kind": "receipt",
        "caption": "4 batches · 20 LLM calls · 1 tool call · 296.8 s",
    },
    {
        "id": "s08",
        "kind": "run",
        "caption": "No login · no wallet · no cloud model · no API key",
    },
    {
        "id": "s09",
        "kind": "close",
        "caption": "2B-Sieve · OpenMinion 0.1.27 · Cortensor Hackathon #5",
    },
]

NARRATION = {
    "s01": "Your purchase register claims one lakh seventy thousand eight hundred thirty rupees and fifty paise. G S T R two B makes one lakh seventy thousand one hundred five eligible. One real local run backs one lakh sixty-four thousand one hundred sixty-five rupees and blocks a wrong-invoice match.",
    "s02": "Two public issue reports show the risk. A fixed one-rupee tolerance sends a two-fifty rounding bill to manual review. A loose matcher assigns seven seven seven seven and seven seven seven one as the same invoice. So exact stays exact. The model only advises.",
    "s03": "The exact matcher locks thirty-two invoices in Python. Five rows have a close candidate. OpenMinion sends those five to a local Kwen two point five three B model. The model proposes five matches, including seven seven seven seven to seven seven seven one.",
    "s04": "The validator accepts four. The wrong-number proposal is rejected because no approved alias links them. The four reviewed matches enter one approval batch. The tool receives a batch I D, not invoice values.",
    "s05": "Here is the trap. Same G S T I N, same date, same one thousand eight hundred rupees of tax. The model proposed it. Code rejected it. A forced unit test reproduces that rejection.",
    "s06": "The other four are real exceptions: two prefix aliases from last month, and two rounding differences at two rupees fifty and three rupees. The recorded run uses the unattended allow flag. The report says no human was prompted. The default mode asks a person.",
    "s07": "The run used four review batches, twenty L L M calls, one tool call, and just under five minutes on a local three B model. OpenMinion measured provider Oh-lah-mah and model role brain orchestrator. Kwen two point five three B is the label supplied in the setup.",
    "s08": "From a clean clone: install, pull Qwen, run. The deterministic analysis is instant. The model run takes minutes. No login, no wallet, no API key.",
    "s09": "Two B Siv. Built with OpenMinion zero point one point twenty-seven for Cortensor Hackathon five.",
}


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def rounded(draw: ImageDraw.ImageDraw, box, radius=18, fill=SHEET, outline=(210, 201, 185), width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def paper_base(dark: bool = False) -> Image.Image:
    image = Image.new("RGB", (W, H), DARK if dark else PAPER)
    draw = ImageDraw.Draw(image)
    if not dark:
        for y in range(0, CAPTION_TOP, 32):
            draw.line((0, y, W, y), fill=(231, 224, 211), width=1)
    else:
        for y in range(0, CAPTION_TOP, 32):
            draw.line((0, y, W, y), fill=DARK_LINE, width=1)
    return image


def header(draw: ImageDraw.ImageDraw, dark: bool = False) -> None:
    color = CREAM if dark else INK
    muted = (178, 187, 204) if dark else MUTED
    draw.text((M, 28), "2B-Sieve", font=font(GEORGIA_BOLD, 32), fill=color)
    draw.text(
        (M, 70),
        "GSTR-2B · synthetic 40-invoice holdout",
        font=font(MENLO, 18),
        fill=muted,
    )
    draw.text(
        (W - M, 34),
        "Cortensor Hackathon #5 · OpenMinion 0.1.27",
        font=font(MENLO, 18),
        fill=muted,
        anchor="ra",
    )
    draw.line((M, 100, W - M, 100), fill=(101, 111, 132) if dark else INK, width=2)


def wrap(text: str, face: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if not current or face.getlength(trial) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def caption(image: Image.Image, text: str) -> None:
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, CAPTION_TOP, W, H), fill=INK)
    draw.line((0, CAPTION_TOP, W, CAPTION_TOP), fill=(220, 211, 193), width=2)
    face = font(HELVETICA, 56)
    lines = wrap(text, face, W - 2 * M)
    line_height = 66
    total = line_height * len(lines)
    y = CAPTION_TOP + (H - CAPTION_TOP - total) / 2
    for line in lines:
        draw.text((M, y), line, font=face, fill=CREAM)
        y += line_height


def stamp(image: Image.Image, text: str, center: tuple[int, int], angle: int, color, size: int = 74) -> None:
    face = font(GEORGIA_BOLD, size)
    width = int(face.getlength(text)) + 64
    height = size + 34
    tile = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle((5, 5, width - 5, height - 5), radius=12, outline=color, width=7)
    d.text((width / 2, height / 2), text, font=face, fill=color, anchor="mm")
    rotated = tile.rotate(angle, expand=True, resample=Image.BICUBIC)
    image.paste(rotated, (int(center[0] - rotated.width / 2), int(center[1] - rotated.height / 2)), rotated)


def scene_hook() -> Image.Image:
    image = paper_base()
    draw = ImageDraw.Draw(image)
    header(draw)
    draw.text((M, 170), "₹1,64,165.00", font=font(GEORGIA_BOLD, 150), fill=INK)
    draw.text((M, 350), "backed by GSTR-2B evidence", font=font(GEORGIA, 64), fill=INK)
    draw.text((M, 455), "36 of 40 register invoices matched.", font=font(HELVETICA, 34), fill=MUTED)
    draw.text((M, 505), "4 register exceptions remain open. ₹6,665.50 is held back.", font=font(HELVETICA, 34), fill=MUTED)
    rounded(draw, (1135, 140, 1824, 760), radius=18)
    draw.text((1200, 190), "Approval state", font=font(MENLO, 22), fill=MUTED)
    draw.text((1200, 235), "Callback allowed once by", font=font(HELVETICA, 28), fill=INK)
    draw.text((1200, 275), "--approval allow (unattended)", font=font(HELVETICA, 28), fill=INK)
    draw.text((1200, 315), "no human was prompted.", font=font(HELVETICA, 28), fill=INK)
    stamp(image, "Blocked", (1550, 515), -6, RED, 88)
    draw.text((1200, 610), "7777 ≠ 7771", font=font(MENLO, 42), fill=RED)
    draw.text((1200, 665), "wrong number, same tax", font=font(MENLO, 22), fill=MUTED)
    caption(image, SCENES[0]["caption"])
    return image


def scene_problem() -> Image.Image:
    image = paper_base()
    draw = ImageDraw.Draw(image)
    header(draw)
    draw.text((M, 135), "Two real failure modes", font=font(GEORGIA_BOLD, 68), fill=INK)
    rounded(draw, (M, 250, 938, 760), radius=18)
    rounded(draw, (982, 250, W - M, 760), radius=18)
    draw.text((150, 300), "Fixed ₹1 tolerance", font=font(GEORGIA_BOLD, 44), fill=INK)
    for i, line in enumerate(wrap("A ₹2.50 rounding bill becomes manual work.", font(GEORGIA, 39), 680)):
        draw.text((150, 395 + i * 52), line, font=font(GEORGIA, 39), fill=INK)
    draw.text((150, 650), "Public issue #5278 · india-compliance", font=font(MENLO, 22), fill=MUTED)
    draw.text((1038, 300), "Loose allocation", font=font(GEORGIA_BOLD, 44), fill=INK)
    draw.text((1038, 385), "7777 = 7771?", font=font(GEORGIA_BOLD, 70), fill=RED)
    draw.line((1040, 500, 1520, 500), fill=RED, width=5)
    for i, line in enumerate(wrap("Different invoice numbers allocated as matched.", font(GEORGIA, 34), 700)):
        draw.text((1038, 540 + i * 48), line, font=font(GEORGIA, 34), fill=INK)
    draw.text((1038, 650), "Public issue #4642 · india-compliance", font=font(MENLO, 22), fill=MUTED)
    draw.text((M, 800), "Exact stays exact. The model only advises.", font=font(GEORGIA, 44), fill=INK)
    caption(image, SCENES[1]["caption"])
    return image


TERMINAL_LINES = [
    ('$ python -m two_b_sieve run --approval allow --model-label "Ollama qwen2.5:3b"', (190, 226, 255)),
    ("[approval] commit_reviewed_matches", GOLD),
    ("  batch=2bsieve-102026-reviewed -> AUTO-ALLOW (unattended --approval allow)", GOLD),
    ("", CREAM),
    ("2B-Sieve", CREAM),
    ("  40 purchase rows  ·  40 GSTR-2B documents", (220, 226, 238)),
    ("  32 exact  ·  8 exceptions  ·  3 portal-only", (220, 226, 238)),
    ("", CREAM),
    ("  Safely locked        ₹1,10,880.00", (220, 226, 238)),
    ("  Model reviewed       5 candidate rows; 3 rule-escalated", (220, 226, 238)),
    ("  Model proposed       5 matches", GOLD),
    ("  Validator accepted   4 matches", (141, 214, 160)),
    ("  Ready to claim       ₹1,64,165.00", CREAM),
    ("  GSTR-2B eligible     ₹1,70,105.00", (141, 214, 160)),
    ("  Open / blocked       ₹6,665.50", GOLD),
    ("", CREAM),
    ("  Real OpenMinion run. Approval mode: allow · committed", CREAM),
]


def terminal_base() -> Image.Image:
    image = paper_base(dark=True)
    draw = ImageDraw.Draw(image)
    header(draw, dark=True)
    rounded(draw, (M, 130, W - M, 900), radius=18, fill=DARK_PANEL, outline=(39, 54, 80), width=2)
    draw.rectangle((M + 2, 130, W - M - 2, 184), fill=(15, 26, 46))
    draw.text((M + 28, 146), "Recorded CLI run · OpenMinion 0.1.27", font=font(MENLO, 21), fill=(178, 187, 204))
    draw.line((M + 2, 184, W - M - 2, 184), fill=(39, 54, 80), width=1)
    caption(image, SCENES[2]["caption"])
    return image


def terminal_frames(duration: float) -> None:
    base = terminal_base()
    face = font(MENLO, 28)
    lines = TERMINAL_LINES
    start = 0.4
    end = max(start + 1, duration - 2.2)
    if FRAMES.exists():
        for old in FRAMES.glob("*.png"):
            old.unlink()
    FRAMES.mkdir(parents=True, exist_ok=True)
    count = math.ceil(duration * 30)
    for frame_number in range(count):
        t = frame_number / 30
        image = base.copy()
        draw = ImageDraw.Draw(image)
        visible = 0
        if t >= start:
            visible = int((t - start) / (end - start) * len(lines)) + 1
        visible = max(0, min(len(lines), visible))
        y = 200
        for index, (text, color) in enumerate(lines[:visible]):
            if text:
                draw.text((M + 30, y), text, font=face, fill=color)
            y += 40
        image.save(FRAMES / f"{frame_number:05d}.png")


def scene_report() -> Image.Image:
    image = paper_base()
    draw = ImageDraw.Draw(image)
    header(draw)
    table = Image.open(ASSETS / "report_table.png").convert("RGB")
    target_width = 1500
    table = table.resize(
        (target_width, int(table.height * target_width / table.width)),
        Image.LANCZOS,
    )
    image.paste(table, ((W - target_width) // 2, 104))
    caption(image, SCENES[3]["caption"])
    return image


def scene_trap() -> Image.Image:
    image = paper_base()
    draw = ImageDraw.Draw(image)
    header(draw)
    draw.text((M, 150), "7777", font=font(GEORGIA_BOLD, 150), fill=INK)
    draw.text((545, 150), "≠", font=font(GEORGIA_BOLD, 150), fill=RED)
    draw.text((735, 150), "7771", font=font(GEORGIA_BOLD, 150), fill=INK)
    draw.text((M, 350), "Same GSTIN · same date · ₹1,800 tax", font=font(HELVETICA, 34), fill=MUTED)
    trap = Image.open(ASSETS / "report_trap.png").convert("RGB")
    target_width = W - 2 * M
    trap = trap.resize((target_width, int(trap.height * target_width / trap.width)), Image.LANCZOS)
    image.paste(trap, (M, 500))
    draw.text((M, 815), "The model proposed it. Code rejected it.", font=font(GEORGIA, 38), fill=INK)
    caption(image, SCENES[4]["caption"])
    return image


def scene_reviewed() -> Image.Image:
    image = paper_base()
    draw = ImageDraw.Draw(image)
    header(draw)
    draw.text((M, 135), "Four reviewed, one blocked", font=font(GEORGIA_BOLD, 64), fill=INK)
    draw.text((M, 220), "One approval callback allowed the batch once.", font=font(HELVETICA, 28), fill=MUTED)
    rounded(draw, (M, 285, W - M, 850), radius=18)
    headers = ["Book → GSTR-2B", "Why", "ITC", "Outcome"]
    xs = [M + 34, 890, 1320, 1560]
    header_face = font(MENLO, 22)
    for x, label in zip(xs, headers):
        draw.text((x, 310), label, font=header_face, fill=MUTED)
    draw.line((M + 20, 350, W - M - 20, 350), fill=(210, 201, 185), width=2)
    rows = [
        ("1015 → INV/26-27/1015", "Alias · prior month", "₹30,785.00", "Reviewed"),
        ("1021 → INV/26-27/1021", "Alias · prior month", "₹5,400.00", "Reviewed"),
        ("ME/26-27/204", "Rounding +₹2.50", "₹7,200.00", "Reviewed"),
        ("NP/26-27/309", "Rounding +₹3.00", "₹9,900.00", "Reviewed"),
        ("7777 → 7771", "Wrong number", "₹1,800.00", "Blocked"),
    ]
    y = 370
    for row in rows:
        color = RED if row[3] == "Blocked" else INK
        draw.text((xs[0], y), row[0], font=font(MENLO, 25), fill=color)
        draw.text((xs[1], y), row[1], font=font(HELVETICA, 25), fill=color)
        draw.text((xs[2], y), row[2], font=font(MENLO, 25), fill=color)
        draw.text((xs[3], y), row[3], font=font(HELVETICA, 25), fill=color)
        draw.line((M + 20, y + 56, W - M - 20, y + 56), fill=(226, 219, 205), width=1)
        y += 88
    draw.text((M, 870), "Recorded mode: unattended --approval allow · no human prompted", font=font(MENLO, 24), fill=MUTED)
    caption(image, SCENES[5]["caption"])
    return image


def scene_receipt() -> Image.Image:
    image = paper_base()
    draw = ImageDraw.Draw(image)
    header(draw)
    draw.text((M, 135), "Recorded run", font=font(GEORGIA_BOLD, 64), fill=INK)
    rounded(draw, (330, 235, 1590, 875), radius=18)
    stamp(image, "Recorded", (1500, 300), 5, GREEN, 56)
    rows = [
        ("Review batches", "4"),
        ("LLM calls", "20  (12 review + 8 approval)"),
        ("Tool calls", "1"),
        ("Duration", "296.8 s"),
        ("Provider (SDK)", "ollama"),
        ("Model role (SDK)", "brain-orchestrator"),
        ("Operator label", "Ollama qwen2.5:3b"),
        ("Fixture", "synthetic 40-invoice holdout"),
    ]
    y = 290
    for label, value in rows:
        draw.text((390, y), label, font=font(HELVETICA, 30), fill=MUTED)
        draw.text((880, y), value, font=font(MENLO, 30), fill=INK)
        draw.line((390, y + 54, 1510, y + 54), fill=(224, 215, 199), width=1)
        y += 68
    caption(image, SCENES[6]["caption"])
    return image


def scene_run() -> Image.Image:
    image = paper_base(dark=True)
    draw = ImageDraw.Draw(image)
    header(draw, dark=True)
    rounded(draw, (M, 130, W - M, 900), radius=18, fill=DARK_PANEL, outline=(39, 54, 80), width=2)
    draw.text((M + 30, 158), "Run it", font=font(GEORGIA_BOLD, 44), fill=CREAM)
    commands = [
        "git clone https://github.com/safwaankira/2b-sieve.git",
        "cd 2b-sieve",
        "python3.11 -m venv .venv",
        '.venv/bin/python -m pip install -e ".[dev]"',
        "ollama pull qwen2.5:3b",
        'export OPENMINION_HOME="$PWD/.openminion-home"',
        'export OPENMINION_DATA_ROOT="$PWD/.openminion-home/.openminion"',
        ".venv/bin/openminion setup --provider ollama --model qwen2.5:3b --no-chat",
        ".venv/bin/python -m two_b_sieve analyze",
        ".venv/bin/python -m two_b_sieve run --approval prompt",
    ]
    face = font(MENLO, 27)
    y = 235
    for command in commands:
        draw.text((M + 34, y), command, font=face, fill=(211, 225, 247))
        y += 60
    draw.text((M + 34, 860), "Full setup, evidence and limits: README.md", font=font(MENLO, 22), fill=(151, 166, 190))
    caption(image, SCENES[7]["caption"])
    return image


def scene_close() -> Image.Image:
    image = paper_base()
    draw = ImageDraw.Draw(image)
    header(draw)
    draw.text((M, 220), "2B-Sieve", font=font(GEORGIA_BOLD, 150), fill=INK)
    draw.text((M, 430), "Local-first GSTR-2B reconciliation", font=font(GEORGIA, 52), fill=INK)
    draw.text((M, 530), "Built with OpenMinion 0.1.27 for Cortensor Hackathon #5", font=font(HELVETICA, 30), fill=MUTED)
    draw.text((M, 620), "github.com/safwaankira/2b-sieve", font=font(MENLO, 30), fill=RED)
    stamp(image, "MIT", (1540, 380), -6, GREEN, 82)
    caption(image, SCENES[8]["caption"])
    return image


STATIC_RENDERERS = {
    "hook": scene_hook,
    "problem": scene_problem,
    "report": scene_report,
    "trap": scene_trap,
    "reviewed": scene_reviewed,
    "receipt": scene_receipt,
    "run": scene_run,
    "close": scene_close,
}


def audio_duration(path: Path) -> float:
    text = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        text=True,
    )
    return float(text.strip())


def ensure_audio() -> None:
    AUDIO.mkdir(parents=True, exist_ok=True)
    for scene in SCENES:
        path = AUDIO / f"{scene['id']}.aiff"
        if not path.exists():
            subprocess.run(
                [
                    "say",
                    "-v",
                    "Ava (Premium)",
                    "-r",
                    "166",
                    "-o",
                    str(path),
                    NARRATION[scene["id"]],
                ],
                check=True,
            )


def encode_static(image_path: Path, audio_path: Path, output_path: Path, duration: float) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-framerate",
            "30",
            "-i",
            str(image_path),
            "-i",
            str(audio_path),
            "-filter_complex",
            "[1:a]apad=pad_dur=0.8,aresample=48000[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(output_path),
        ],
        check=True,
    )


def encode_terminal(audio_path: Path, output_path: Path, duration: float) -> None:
    frame_count = len(list(FRAMES.glob("*.png")))
    if frame_count < math.ceil(duration * 30):
        raise SystemExit(f"need more terminal frames: {frame_count}")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-framerate",
            "30",
            "-i",
            str(FRAMES / "%05d.png"),
            "-i",
            str(audio_path),
            "-filter_complex",
            "[1:a]apad=pad_dur=0.8,aresample=48000[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(output_path),
        ],
        check=True,
    )


def main() -> int:
    SEGMENTS.mkdir(parents=True, exist_ok=True)
    (ROOT / "demo" / "assets").mkdir(parents=True, exist_ok=True)
    ensure_audio()
    segment_paths: list[Path] = []
    manifest = []
    for index, scene in enumerate(SCENES):
        audio_path = AUDIO / f"{scene['id']}.aiff"
        audio_seconds = audio_duration(audio_path)
        duration = audio_seconds + 0.8
        image_path = ROOT / "demo" / "assets" / f"story_{scene['id']}.png"
        segment_path = SEGMENTS / f"{scene['id']}.mp4"
        if scene["kind"] == "terminal":
            terminal_frames(duration)
            encode_terminal(audio_path, segment_path, duration)
        else:
            image = STATIC_RENDERERS[scene["kind"]]()
            image.save(image_path)
            encode_static(image_path, audio_path, segment_path, duration)
        segment_paths.append(segment_path)
        manifest.append(
            {
                "id": scene["id"],
                "kind": scene["kind"],
                "audio_seconds": round(audio_seconds, 2),
                "video_seconds": round(duration, 2),
                "caption": scene["caption"],
            }
        )
        print(scene["id"], scene["kind"], f"{duration:.2f}s")
    concat = ROOT / "demo" / "segments" / "concat.txt"
    concat.write_text(
        "\n".join(f"file '{path.name}'" for path in segment_paths) + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(VIDEO),
        ],
        check=True,
    )
    (ROOT / "demo" / "video_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    total = sum(item["video_seconds"] for item in manifest)
    print(f"wrote {VIDEO} ({total:.1f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
