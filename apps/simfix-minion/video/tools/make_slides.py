"""Draws the still slides for the demo video at 1920x1080 (same colours as the terminal clips).

    python3 make_slides.py   # writes ../slides/*.png
"""
import os
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
BG, BAR, FG, DIM, ACC, GRN, YEL = (18, 20, 26), (36, 40, 52), (235, 235, 235), (160, 165, 180), (90, 200, 230), (110, 220, 120), (230, 200, 90)
D = "/usr/share/fonts/truetype/dejavu/"
F = lambda n, s: ImageFont.truetype(D + n, s)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "slides")
os.makedirs(OUT, exist_ok=True)


def slide(name, draw_fn):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    draw_fn(d)
    img.save(os.path.join(OUT, name))
    print(name)


def title(d):
    d.text((160, 330), "SimFix Minion", font=F("DejaVuSans-Bold.ttf", 110), fill=FG)
    d.text((160, 480), "An OpenMinion agent that fixes failing Verilog designs.", font=F("DejaVuSans.ttf", 48), fill=ACC)
    d.text((160, 560), "Nothing is edited without a human's approval.", font=F("DejaVuSans.ttf", 48), fill=FG)
    d.text((160, 760), "Cortensor Hackathon #5  ·  openminion==0.1.26  ·  MIT", font=F("DejaVuSansMono.ttf", 34), fill=DIM)
    d.text((160, 815), "Cheng-En Cheng, NTUST EE", font=F("DejaVuSansMono.ttf", 34), fill=DIM)


def loop(d):
    d.text((160, 120), "The loop", font=F("DejaVuSans-Bold.ttf", 72), fill=FG)
    steps = ["Run the testbench (Icarus Verilog), read the mismatches",
             "Read the spec and the RTL",
             "Propose the smallest exact-text patch",
             "OpenMinion action policy: wait for human approval",
             "Re-simulate; independent reviewer agent checks the diff",
             "Harness re-runs the sim itself: \"fixed\" never rests on the model"]
    for i, s in enumerate(steps):
        y = 280 + i * 105
        col = YEL if i == 3 else (GRN if i == 5 else FG)
        d.text((160, y), f"{i + 1}.", font=F("DejaVuSansMono-Bold.ttf", 46), fill=ACC)
        d.text((260, y), s, font=F("DejaVuSans.ttf", 46), fill=col)


def findings(d):
    d.text((160, 110), "SDK findings: 13 probes, 10 findings", font=F("DejaVuSans-Bold.ttf", 66), fill=FG)
    d.text((160, 200), "OpenMinion 0.1.26 · reproducible with probes/run_probes.py", font=F("DejaVuSansMono.ttf", 32), fill=DIM)
    rows = [("F1", "output_type schema is never sent to the model", FG),
            ("F2", "repeat-call guard blocks re-verification (bug, unreported)", YEL),
            ("F3", "JSON-looking strings in submit_output get decoded (known, #1050)", FG),
            ("F4", "subagent() with tools can't run inside a parent tool", FG),
            ("F5", "a denied confirmation ends the whole turn", FG),
            ("F7", "one fix run: 8 tool calls, 20 model requests", FG),
            ("F8", "closure judge context can drop the newest evidence", FG)]
    for i, (k, s, col) in enumerate(rows):
        y = 300 + i * 95
        d.text((160, y), k, font=F("DejaVuSansMono-Bold.ttf", 44), fill=ACC)
        d.text((290, y), s, font=F("DejaVuSans.ttf", 44), fill=col)
    d.text((160, 980), "Full list (F1-F10) in probes/FINDINGS.md", font=F("DejaVuSansMono.ttf", 32), fill=DIM)


def end(d):
    d.text((160, 380), "Thanks for watching", font=F("DejaVuSans-Bold.ttf", 96), fill=FG)
    d.text((160, 530), "Code, findings and bug report: see the repository README", font=F("DejaVuSans.ttf", 46), fill=ACC)
    d.text((160, 610), "<REPO_URL>", font=F("DejaVuSansMono.ttf", 44), fill=DIM)
    d.text((160, 690), "Runs on Cortensor: --provider cortensor-portal", font=F("DejaVuSansMono.ttf", 34), fill=FG)
    d.text((160, 800), "SimFix Minion · Cortensor Hackathon #5", font=F("DejaVuSansMono.ttf", 34), fill=DIM)


def placeholder(d):
    d.rectangle([60, 60, W - 60, H - 60], outline=YEL, width=8)
    d.text((160, 340), "PLACEHOLDER, NOT FOR THE FINAL VIDEO", font=F("DejaVuSans-Bold.ttf", 70), fill=YEL)
    d.text((160, 470), "Replace with clips/04_real_run.mp4 (real model run).", font=F("DejaVuSans.ttf", 46), fill=FG)
    d.text((160, 545), "Recorded on Ivan's machine with his own key:", font=F("DejaVuSans.ttf", 46), fill=FG)
    d.text((160, 625), "PROVIDER=gemini bash video/tools/make_clips.sh 04_real_run", font=F("DejaVuSansMono.ttf", 38), fill=ACC)


slide("01_title.png", title)
slide("01b_loop.png", loop)
slide("04_PLACEHOLDER_real_run.png", placeholder)
slide("06_findings.png", findings)
slide("08_end.png", end)
