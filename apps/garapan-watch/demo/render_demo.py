"""Render the hackathon demo video: slides with real terminal output +
one TTS narration pass, assembled with ffmpeg. Run from repo root."""
import subprocess, textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo" / "frames"; OUT.mkdir(exist_ok=True)
W, H = 1280, 720
BG, FG, ACC, DIM = (13, 17, 23), (230, 237, 243), (63, 185, 80), (139, 148, 158)
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"

def slide(name, title, body, mono=False):
    img = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(img)
    d.text((60, 48), title, font=ImageFont.truetype(SANS, 40), fill=ACC)
    font = ImageFont.truetype(MONO if mono else SANS, 21 if mono else 27)
    y = 130
    for line in body.split("\n"):
        for part in textwrap.wrap(line, 88 if mono else 62) or [""]:
            d.text((60, y), part, font=font, fill=FG); y += 30 if mono else 38
    img.save(OUT / name)

brief = (ROOT / "docs" / "sample-brief.md").read_text()
summary = brief.split("## Summary")[1].split("## Projects")[0].strip()
projects = brief.split("## Projects")[1].split("## Anomalies")[0].strip()
anomalies = brief.split("## Anomalies")[1].split("## Approval")[0].strip()

slide("01.png", "Garapan Watch",
      "A read-only monitoring agent for daily testnet operations\n"
      "Built with the OpenMinion 0.1 Python SDK\n"
      "Cortensor Hackathon #5\n\n"
      "Faucet claims, check-ins, volume pushes, XP farms, a trading bot —\n"
      "each writes its own log, and failures hide in the noise.")
slide("02.png", "How it works",
      "collectors  ->  proof JSONs / logs -> ProjectStatus (read-only)\n"
      "anomalies   ->  deterministic rules flag what matters\n"
      "agent       ->  OpenMinion Agent + 2 run-scoped READ_ONLY tools\n"
      "                model narrates + prioritizes; code decides\n"
      "brief       ->  markdown draft + human approval gate\n\n"
      "No tool can post, sign, or spend.")
slide("03.png", "Real run — projects", projects.replace("**", ""), mono=True)
slide("04.png", "Model-backed summary (OpenMinion)", summary)
slide("05.png", "Anomalies + approval gate",
      anomalies.replace("**", "") +
      "\n\nDraft only - awaiting human approval.\n"
      "8 SDK rough edges documented in FEEDBACK.md", mono=True)
print("slides done")
