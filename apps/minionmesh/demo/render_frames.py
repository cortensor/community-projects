"""Render the MinionMesh demo frames with PIL.

Every quoted agent output on these frames is a verbatim excerpt from the
recorded runs in ../examples/ (run_transcript.txt, run1_fallback_transcript.txt,
probes_output.txt). Design/diagram frames are labelled as such.
"""
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
TEXT = (230, 237, 243)
MUTED = (139, 148, 158)
ACCENT = (88, 166, 255)
GREEN = (63, 185, 80)
RED = (248, 81, 73)
AMBER = (210, 153, 34)
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANSB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def wrap(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        trial = (cur + " " + w_).strip()
        if draw.textlength(trial, font=fnt) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


def base(title, subtitle=None, tag=None):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 10], fill=ACCENT)
    d.text((90, 70), title, font=font(SANSB, 64), fill=TEXT)
    y = 165
    if subtitle:
        d.text((92, y), subtitle, font=font(SANS, 34), fill=MUTED)
        y += 60
    if tag:
        d.text((92, y), tag, font=font(MONO, 26), fill=AMBER)
    return img, d


def panel(d, x, y, w_, h_, outline=BORDER):
    d.rounded_rectangle([x, y, x + w_, y + h_], radius=14, fill=PANEL, outline=outline, width=2)


def mono_block(d, x, y, max_w, lines, size=30, color=TEXT, lh=44):
    f = font(MONO, size)
    for ln in lines:
        for sub in wrap(d, ln, f, max_w) if ln else [""]:
            d.text((x, y), sub, font=f, fill=color)
            y += lh
        y += 6
    return y


def save(img, name):
    img.save(f"frames/{name}.png")
    print("wrote", name)


# ---- Frame 1: title -------------------------------------------------------
img, d = base("MinionMesh", "A three-agent research desk built on the OpenMinion SDK")
d.text((92, 320), "Cortensor Hackathon #5", font=font(SANSB, 44), fill=ACCENT)
lines = [
    "OpenMinion 0.1.24  ·  Python 3.12",
    "Model: qwen2.5:1.5b (local, Ollama, CPU) — a real model run",
    "No cloud models · No API keys · No echo provider",
    "",
    "Researcher → Critic → Coordinator",
    "Custom corpus tools · Sessions · Streaming & error probes",
]
y = 430
for ln in lines:
    d.text((92, y), ln, font=font(SANS, 36), fill=TEXT if ln else TEXT)
    y += 58
d.text((92, 950), "Every agent output shown in this video is a verbatim recorded run.", font=font(SANS, 30), fill=MUTED)
save(img, "f1")

# ---- Frame 2: design ------------------------------------------------------
img, d = base("The desk", "Design diagram (illustration, not a run output)")
boxes = [
    ("RESEARCHER", "reads corpus via tools", "list_sources · read_source", ACCENT),
    ("CRITIC", "grades every claim", "SUPPORTED / UNSUPPORTED / CONTRADICTED", AMBER),
    ("COORDINATOR", "merges supported claims", "final brief + session follow-up", GREEN),
]
x = 90
for name, role, detail, col in boxes:
    panel(d, x, 330, 540, 300)
    d.rectangle([x, 330, x + 540, 344], fill=col)
    d.text((x + 30, 380), name, font=font(SANSB, 40), fill=TEXT)
    d.text((x + 30, 445), role, font=font(SANS, 30), fill=MUTED)
    for i, sub in enumerate(wrap(d, detail, font(MONO, 25), 480)):
        d.text((x + 30, 510 + i * 36), sub, font=font(MONO, 25), fill=TEXT)
    if x < 1300:
        d.text((x + 548, 450), "→", font=font(SANSB, 44), fill=MUTED)
    x += 580
panel(d, 90, 700, 1740, 200)
d.text((120, 730), "Corpus: 4 self-written reference notes on the bicycle — plus one deliberately", font=font(SANS, 32), fill=TEXT)
d.text((120, 785), "unverified clippings file (04_common_claims.md) with 5 popular claims for the Critic to catch.", font=font(SANS, 32), fill=TEXT)
d.text((120, 845), "Tools are declared with @tool(min_scope=\"READ_ONLY\", idempotent=True).", font=font(MONO, 28), fill=MUTED)
save(img, "f2")

# ---- Frame 3: grounded success -------------------------------------------
img, d = base("What worked: grounded tool use", "RECORDED OUTPUT — examples/run_transcript.txt, Section A", tag="plain Agent · native tool strategy · session minionmesh-tooltest")
panel(d, 90, 300, 1740, 430, outline=GREEN)
y = mono_block(d, 130, 340, 1660, [
    'researcher: The first fact from the \'01_origins.md\' source',
    'document is:',
    '',
    '"In 1817, Karl Drais demonstrated a wooden two-wheeled machine',
    'in Mannheim, Germany. Riders pushed themselves along with',
    'their feet. It had no pedals and is usually called the',
    'draisine or "running machine"."',
], size=32, lh=48)
d.text((92, 790), "Elapsed: 758 s  ·  Quote matches corpus/01_origins.md verbatim", font=font(SANS, 34), fill=TEXT)
d.text((92, 850), "Tool execution verified in OpenMinion's state store: run.waiting_tool event,", font=font(SANS, 30), fill=MUTED)
d.text((92, 895), "session minionmesh-tooltest, 2026-12-03 02:25:17Z → 02:37:51Z.", font=font(SANS, 30), fill=MUTED)
save(img, "f3")

# ---- Frame 4: pipeline failure -------------------------------------------
img, d = base("What failed: the subagent() pipeline", "RECORDED OUTPUT — examples/run1_fallback_transcript.txt (complete run, 935 s)")
panel(d, 90, 290, 1740, 300, outline=RED)
d.text((130, 315), "Researcher (never called a tool — answered from memory):", font=font(SANSB, 30), fill=RED)
mono_block(d, 130, 365, 1660, [
    '"3. The development of the safety bicycle in 1889 was crucial..."',
    '"6. The invention of the bicycle handlebar by Louis-Joseph',
    'Vigati in 1870 improved comfort and stability."',
], size=29, lh=42)
panel(d, 90, 630, 1740, 250, outline=RED)
d.text((130, 655), "Critic (refused by the runtime's freshness gate):", font=font(SANSB, 30), fill=RED)
mono_block(d, 130, 705, 1660, [
    '"I couldn\'t provide a grounded current regulation answer because',
    'Missing live-data evidence for a freshness-sensitive answer.."',
], size=29, lh=42)
d.text((92, 930), "State store: ZERO tool-call events for the whole run. Nothing flagged either failure.", font=font(SANS, 30), fill=MUTED)
save(img, "f4")

# ---- Frame 5: probes ------------------------------------------------------
img, d = base("Probes: streaming & error handling", "RECORDED OUTPUT — examples/probes_output.txt")
panel(d, 90, 290, 1740, 210, outline=AMBER)
d.text((130, 312), "run_stream:", font=font(SANSB, 30), fill=AMBER)
mono_block(d, 130, 358, 1660, [
    "TypeError: 'AgentRunResult' object is not iterable",
    "(it returns a finished result — it does not yield events)",
], size=29, lh=42)
panel(d, 90, 540, 1740, 210, outline=GREEN)
d.text((130, 562), "Non-existent model:", font=font(SANSB, 30), fill=GREEN)
mono_block(d, 130, 608, 1660, [
    "ProviderError: ... ollama request failed with HTTP 404:",
    "model 'qwen2.5:99b-does-not-exist' not found ...",
], size=29, lh=42)
panel(d, 90, 790, 1740, 210, outline=GREEN)
d.text((130, 812), "Tool error via agent (read_source on a missing file):", font=font(SANSB, 30), fill=GREEN)
mono_block(d, 130, 858, 1660, [
    '"The requested file \'99_missing.md\' could not be found..."',
    "— tool executed (run.waiting_tool), error relayed accurately",
], size=29, lh=42)
save(img, "f5")

# ---- Frame 6: lessons -----------------------------------------------------
img, d = base("What we learned", "Full notes with evidence: README.md — “What We Learned”")
lessons = [
    ("1.", "Tool grounding at 1.5B fails silently — fluent, wrong, unflagged.", RED),
    ("2.", "native strategy + imperative prompts is what makes tools fire.", GREEN),
    ("3.", "Local-model runs make many internal calls: raise the timeouts.", AMBER),
    ("4.", "The SQLite event store is the ground truth for what really ran.", ACCENT),
]
y = 320
for num, txt, col in lessons:
    panel(d, 90, y, 1740, 130)
    d.text((130, y + 38), num, font=font(SANSB, 40), fill=col)
    d.text((210, y + 42), txt, font=font(SANS, 36), fill=TEXT)
    y += 165
d.text((92, 950), "Also: freshness gate misfires on offline tasks · subagent() children inherit the parent profile · absolute storage.path in generated config.", font=font(SANS, 27), fill=MUTED)
save(img, "f6")

# ---- Frame 7: close -------------------------------------------------------
img, d = base("MinionMesh", "Open source — MIT license")
d.text((92, 330), "github.com/Devinricho22/minionmesh", font=font(MONO, 52), fill=ACCENT)
lines = [
    "Code · corpus · every recorded transcript (failures included)",
    "Building Blocks Tested · What We Learned · setup & run steps",
    "",
    "Built for Cortensor Hackathon #5 on DoraHacks",
    "Builder: Devin Rico (@devinricho)",
]
y = 460
for ln in lines:
    d.text((92, y), ln, font=font(SANS, 36), fill=TEXT)
    y += 60
save(img, "f7")
print("done")
