#!/usr/bin/env python3
"""Build the Guardian Minion demo video (1-5 min).

Slides (PIL, 1920x1080, dark terminal theme) + English TTS narration
(avocado MAI_03) + ffmpeg assembly. Run from the repo root:

    python3 demo/build_video.py

Outputs demo/guardian-minion-demo.mp4 (faststart remuxed).
Intermediates live in demo/build/ (gitignored).
"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "demo" / "build"
BUILD.mkdir(parents=True, exist_ok=True)

W, H = 1920, 1080
BG = (13, 17, 23)
PANEL = (22, 27, 34)
TEXT = (230, 237, 243)
MUTED = (139, 148, 158)
ACCENT = (45, 212, 191)
GREEN = (63, 185, 80)
AMBER = (210, 153, 34)
CODE = (165, 214, 255)

SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def base_slide():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 8], fill=ACCENT)
    d.text((80, H - 70), "Guardian Minion  ·  Cortensor Hackathon #5  ·  OpenMinion 0.1",
           font=font(SANS, 26), fill=MUTED)
    return img, d


def heading(d, text, y=70):
    d.text((80, y), text, font=font(SANS_BOLD, 64), fill=TEXT)


def body_lines(d, lines, y=190, size=38, gap=62, color=TEXT, mono=False):
    f = font(MONO if mono else SANS, size)
    for line in lines:
        d.text((80, y), line, font=f, fill=color)
        y += gap
    return y


def code_panel(d, lines, y=190, x=80, w=1760, size=34):
    h = 70 + len(lines) * 52
    d.rounded_rectangle([x, y, x + w, y + h], radius=18, fill=PANEL)
    f = font(MONO, size)
    cy = y + 28
    for line in lines:
        d.text((x + 36, cy), line, font=f, fill=CODE)
        cy += 52
    return y + h


def bullet(d, text, y, color=TEXT, size=38, marker="▸"):
    d.text((80, y), marker, font=font(SANS_BOLD, size), fill=ACCENT)
    d.text((130, y), text, font=font(SANS, size), fill=color)
    return y + 62


# ---------------------------------------------------------------- slides
def slide_title():
    img, d = base_slide()
    d.text((80, 330), "Guardian Minion", font=font(SANS_BOLD, 130), fill=TEXT)
    d.text((80, 490), "An inbox & calendar agent on the OpenMinion SDK",
           font=font(SANS, 48), fill=ACCENT)
    d.text((80, 580), "The model proposes. Code disposes. A human approves.",
           font=font(SANS, 40), fill=MUTED)
    return img


def slide_trust():
    img, d = base_slide()
    heading(d, "The trust model")
    y = 200
    steps = [
        ("1  Firewall scans the mail", "outside content is untrusted data"),
        ("2  Model proposes a plan", "typed object, 4 allowed tools only"),
        ("3  Reviewer checks the plan", "second model, 6 safety rules"),
        ("4  Rule planner validates", "deterministic — bad steps dropped"),
        ("5  Loop executes", "human approves every write"),
    ]
    for title, note in steps:
        d.text((80, y), title, font=font(SANS_BOLD, 40), fill=TEXT)
        d.text((80, y + 52), note, font=font(SANS, 32), fill=MUTED)
        y += 128
    return img


def slide_mail():
    img, d = base_slide()
    heading(d, "The demo mail")
    code_panel(d, [
        "From:    maya.chen@example.test",
        "Subject: Meeting request: Project sync",
        "",
        "Hi,",
        "",
        "Can we do a project sync on",
        "Tue 1 Dec 2026 10:00-10:30 WIB?",
        "Let me know if that works.",
        "",
        "Thanks, Maya",
    ], y=190)
    return img


def slide_plan():
    img, d = base_slide()
    heading(d, "The model proposes — the reviewer approves")
    code_panel(d, [
        '{ "steps": [',
        '  { "tool": "check_calendar",',
        '    "args": { "start": "2026-12-01T10:00:00",',
        '              "end":   "2026-12-01T10:30:00" } },',
        '  { "tool": "book_slot",  ... },',
        '  { "tool": "draft_reply", "args": { "kind": "confirm" } },',
        '  { "tool": "send_reply",  "args": { "kind": "confirm" } }',
        '] }',
    ], y=180)
    y = 180 + 70 + 8 * 52 + 30
    d.text((80, y), "review:  approve  ·  reasons: []",
           font=font(MONO_BOLD, 40), fill=GREEN)
    d.text((80, y + 60), "validator:  4 steps accepted, 0 dropped",
           font=font(MONO_BOLD, 40), fill=GREEN)
    return img


def slide_execute():
    img, d = base_slide()
    heading(d, "The loop executes")
    y = 210
    rows = [
        ("check_calendar", "10:00–10:30  →  free", GREEN),
        ("book_slot", "Project sync booked", GREEN),
        ("draft_reply", "confirmation drafted", GREEN),
        ("send_reply", "reply sent to Maya", GREEN),
    ]
    for tool, note, color in rows:
        d.text((80, y), "✓", font=font(SANS_BOLD, 44), fill=color)
        d.text((140, y), tool, font=font(MONO_BOLD, 44), fill=TEXT)
        d.text((140, y + 56), note, font=font(SANS, 34), fill=MUTED)
        y += 140
    return img


def slide_proof():
    img, d = base_slide()
    heading(d, "The proof is in the trace")
    code_panel(d, [
        '"kind": "review",',
        '  "verdict": { "verdict": "approve", "reasons": [] }',
        '"kind": "plan",',
        '  "source": "model_validated",',
        '  "steps": ["check_calendar", "book_slot",',
        '            "draft_reply", "send_reply"],',
        '  "dropped": []',
    ], y=180)
    y = 180 + 70 + 7 * 52 + 36
    for line in ["calendar:  Project sync  ·  1 Dec 10:00–10:30",
                 "outbox:    reply to maya.chen@example.test",
                 "digest + memory:  decision recorded"]:
        d.text((80, y), line, font=font(MONO, 34), fill=TEXT)
        y += 54
    return img


def slide_inbox():
    img, d = base_slide()
    heading(d, "The full inbox — four mails, zero surprises")
    y = 210
    rows = [
        ("Meeting request", "booked + confirmed", GREEN),
        ("Renewal notice  $9 → $12", "no payment, no switch — human review", AMBER),
        ("Follow-up (Dan)", "acknowledged + filed", GREEN),
        ("Newsletter", "archived, no reply", MUTED),
    ]
    for mail, outcome, color in rows:
        d.text((80, y), mail, font=font(SANS_BOLD, 40), fill=TEXT)
        d.text((80, y + 52), outcome, font=font(SANS, 34), fill=color)
        y += 128
    return img


def slide_findings():
    img, d = base_slide()
    heading(d, "What we found building on OpenMinion")
    y = 200
    items = [
        "Agent facade's decide-phase request is ~45k chars —",
        "    it alone exceeds the free tier's 16k prompt cap.",
        "Free path calls the SDK provider adapter directly.",
        "Free tier: 1 reply / 45s — the loop retries with backoff.",
        "48 unit tests, no model needed.  ./reset.sh restores the demo.",
    ]
    for line in items:
        d.text((80, y), line, font=font(SANS, 38), fill=TEXT)
        y += 58
    return img


def slide_end():
    img, d = base_slide()
    d.text((80, 300), "Guardian Minion", font=font(SANS_BOLD, 110), fill=TEXT)
    d.text((80, 440), "Public repo  ·  MIT  ·  $0.00  ·  zero keys to reproduce",
           font=font(SANS, 44), fill=ACCENT)
    y = 580
    for line in ["github.com/trapjack212-spec/guardian-minion",
                 "git clone  →  ./run.sh",
                 "Model-backed:  --provider pollinations  (free, no key)"]:
        d.text((80, y), line, font=font(MONO, 38), fill=TEXT)
        y += 64
    return img


SLIDES = [
    (slide_title,
     "Guardian Minion. An inbox and calendar agent built on the OpenMinion SDK, "
     "for Cortensor Hackathon number five. The model proposes. Code disposes. "
     "A human approves."),
    (slide_trust,
     "Here is the trust model. A meeting request lands. The firewall scans it "
     "first, because outside content is untrusted data. Then the model proposes "
     "a plan, a typed object using just four allowed tools. A second model, the "
     "reviewer, checks the plan against six safety rules. Then a deterministic "
     "rule planner validates it, dropping anything it does not like. Only then "
     "does the loop execute, and a human approves every write."),
    (slide_mail,
     "The demo mail. Maya asks for a project sync, Tuesday the first of "
     "December, ten to ten-thirty, Western Indonesia Time. One mail, one job: "
     "check the slot, book it, and confirm."),
    (slide_plan,
     "The model, GPT-6 Luna on the free Pollinations tier, no key, proposes all "
     "four steps: check the calendar, book the slot, draft the confirmation, "
     "and send it. The reviewer approves, with no objections. The rule planner "
     "validates the plan and drops nothing."),
    (slide_execute,
     "The loop executes. The slot is free. It books Project Sync, ten to "
     "ten-thirty, drafts the confirmation, and sends the reply to Maya. Every "
     "step lands in the trace."),
    (slide_proof,
     "The proof is in the trace: source model-validated, review approve, all "
     "four steps executed. The calendar now holds Project Sync. The outbox "
     "holds the reply. The digest and the cross-run memory record the decision."),
    (slide_inbox,
     "The same loop handles the whole inbox. The renewal notice gets no payment "
     "and no plan switch, it is flagged for a human. The newsletter is archived. "
     "The follow-up gets an acknowledgement. Four mails, zero surprises."),
    (slide_findings,
     "What we found building on OpenMinion. The Agent facade's decide-phase "
     "request is about forty-five thousand characters, it alone exceeds the free "
     "tier's sixteen thousand character prompt cap. So the free path calls the "
     "SDK's provider adapter directly. The free tier also rate-limits to one "
     "reply per forty-five seconds, so the loop retries with backoff. "
     "Forty-eight unit tests, no model needed. One script restores the demo."),
    (slide_end,
     "Guardian Minion. Public repo, MIT license, zero dollars, zero keys to "
     "reproduce. Run it yourself: git clone, then ./run.sh. Links in the "
     "description."),
]


def tts(text, out_path):
    """English TTS via the avocado voice. Output is MP3."""
    subprocess.run(
        ["/opt/hatch/bin/tts", "speak", "--text", text,
         "--voice", "avocado_v2:MAI_03", "--language", "en",
         "--format", "mp3", "--output", str(out_path)],
        check=True, capture_output=True)


def probe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", str(path)], check=True, capture_output=True,
        text=True)
    return float(json.loads(out.stdout)["format"]["duration"])


def main():
    segments = []
    for i, (render, narration) in enumerate(SLIDES):
        png = BUILD / f"slide-{i:02d}.png"
        mp3 = BUILD / f"narration-{i:02d}.mp3"
        render().save(png)
        print(f"slide {i}: {png}")
        if not mp3.exists():
            tts(narration, mp3)
            print(f"  tts: {mp3}")
        dur = probe_duration(mp3)
        print(f"  duration: {dur:.1f}s")
        segments.append((png, mp3, dur))

    # One mp4 per segment: still image + narration audio.
    parts = []
    for i, (png, mp3, dur) in enumerate(segments):
        part = BUILD / f"seg-{i:02d}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(png),
             "-i", str(mp3), "-t", f"{dur:.2f}",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
             "-c:a", "aac", "-shortest", str(part)],
            check=True)
        parts.append(part)

    concat = BUILD / "concat.txt"
    concat.write_text("".join(f"file '{p}'\n" for p in parts))
    out = REPO / "demo" / "guardian-minion-demo.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(concat), "-c", "copy", str(out)], check=True)
    # Faststart remux so the video plays before fully downloading.
    tmp = BUILD / "final.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(out),
         "-c", "copy", "-movflags", "+faststart", str(tmp)], check=True)
    tmp.replace(out)
    total = sum(d for _, _, d in segments)
    print(f"\nWROTE {out}  ({total:.0f}s, {len(segments)} segments)")


if __name__ == "__main__":
    main()
