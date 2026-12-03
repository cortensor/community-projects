"""Render docs/demo.mp4 from demo/transcript.txt.

Run from the repository root on Windows (it uses Consolas and Segoe UI) with Pillow
and ffmpeg installed: python demo/make_video.py. Frames go to _local/video/.
The pytest scene is a real run made while rendering; every other terminal scene is
the recorded output in demo/transcript.txt.
"""
import ctypes
import io
import os
import re
import shutil
import subprocess
import sys
import textwrap

from PIL import Image, ImageDraw, ImageFont

# Below-normal priority; child processes (pytest, ffmpeg) inherit it.
ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)

W, H = 1280, 720
BG, BAR, CAPBG = (13, 17, 23), (22, 27, 34), (22, 27, 34)
FG, GREY, GREEN, AMBER, RED, CYAN, WHITE = (
    (201, 209, 217), (125, 133, 144), (86, 211, 100), (227, 179, 65),
    (248, 113, 104), (121, 192, 255), (240, 246, 252))
FONTS = "C:/Windows/Fonts/"
MONO = ImageFont.truetype(FONTS + "consola.ttf", 17)
MONOB = ImageFont.truetype(FONTS + "consolab.ttf", 17)
SMALL = ImageFont.truetype(FONTS + "segoeui.ttf", 15)
CAP = ImageFont.truetype(FONTS + "segoeui.ttf", 23)
BIG = ImageFont.truetype(FONTS + "segoeuib.ttf", 60)
MID = ImageFont.truetype(FONTS + "segoeui.ttf", 30)
X0, Y0, LH = 28, 52, 22
ROWS = (592 - Y0) // LH
COLS = int((W - 2 * X0) // MONO.getlength("M"))
TOPBAR = ("Real terminal output, replayed. Model runs: demo/transcript.txt, recorded 2026-12-03, "
          "gemini-3.1-flash-lite (free tier). Waits are cut.")

OUT = "_local/video"
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
frames = []  # (file name, seconds)
starts = []  # seconds at which each scene begins


def save(img, seconds):
    name = f"f{len(frames):04d}.png"
    img.save(os.path.join(OUT, name))
    frames.append((name, seconds))


def base(caption):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 38], fill=BAR)
    d.text((X0, 10), TOPBAR, font=SMALL, fill=GREY)
    d.rectangle([0, 600, W, H], fill=CAPBG)
    if caption:
        lines, line = [], ""
        for word in caption.split():
            trial = (line + " " + word).strip()
            if CAP.getlength(trial) > W - 2 * 40:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
        assert len(lines) <= 4, (len(lines), caption)
        y = 600 + (120 - 29 * len(lines)) // 2
        for text in lines:
            d.text((40, y), text, font=CAP, fill=WHITE)
            y += 29
    return img, d


def colour(text):
    if text.startswith("$ "):
        return WHITE, MONOB
    if text.startswith("[wait cut"):
        return GREY, MONO
    if text.startswith("verdict: "):
        value = text.split(": ")[1]
        return {"ready": GREEN, "needs_work": RED}.get(value, AMBER), MONOB
    if re.match(r"  - #\d+", text):
        return CYAN, MONOB
    if re.match(r"  \w+ +NO", text) or text.startswith("passages the model gave"):
        return RED, MONO
    if re.search(r"\d+ passed", text) or text.startswith("provider requests:"):
        return GREEN, MONOB
    if text.startswith("#") or text.startswith("turn attempts") or text.startswith("session:") or text.startswith("saved:"):
        return GREY, MONO
    return FG, MONO


def term(lines, caption, seconds):
    img, d = base(caption)
    for row, text in enumerate(lines[:ROWS]):
        fill, font = colour(text)
        d.text((X0, Y0 + row * LH), text, font=font, fill=fill)
    save(img, seconds)


def wrap(text):
    if len(text) <= COLS:
        return [text]
    indent = " " * (len(text) - len(text.lstrip()) + 2)
    return textwrap.wrap(text, COLS, subsequent_indent=indent, break_long_words=True)


def play(command, output, captions, holds, wait=None, prefix=None):
    """Type a command, reveal its output, hold on the top screen, then on the end."""
    shown = list(prefix or [])
    for n in range(4, len(command) + 4, 4):
        term(shown + ["$ " + command[:n]], captions[0], 0.07)
    shown.append("$ " + command)
    term(shown, captions[0], 0.4)
    if wait:
        shown.append(f"[wait cut: the command took {wait} s]")
        term(shown, captions[0], 0.8)
    body = [piece for line in output for piece in wrap(line)]
    full = shown + body
    for n in range(len(shown) + 3, min(len(full), ROWS) + 3, 3):
        term(full[:n], captions[0], 0.1)
    term(full, captions[0], holds[0])
    if len(full) > ROWS:
        for top in range(2, len(full) - ROWS + 2, 2):
            top = min(top, len(full) - ROWS)
            term(full[top:], captions[-1], 0.1)
        term(full[len(full) - ROWS:], captions[-1], holds[-1])
    elif len(captions) > 1:
        term(full, captions[-1], holds[-1])


def card(big, lines, seconds, caption=""):
    img, d = base(caption)
    y = 150
    if big:
        d.text((80, y), big, font=BIG, fill=WHITE)
        y += 110
    for text, fill in lines:
        d.text((80, y), text, font=MID, fill=fill)
        y += 52
    save(img, seconds)


def code(path, first, count, caption, seconds, mark=()):
    src = io.open(path, encoding="utf-8").read().splitlines()
    img, d = base(caption)
    d.text((X0, Y0), f"{path}  (lines {first}-{first + count - 1})", font=MONOB, fill=GREY)
    for row in range(count):
        number = first + row
        text = src[number - 1][: COLS - 6]
        fill = AMBER if any(m in text for m in mark) else FG
        d.text((X0, Y0 + (row + 2) * LH), f"{number:4d}  {text}", font=MONO, fill=fill)
    save(img, seconds)


# ---- source material ----
t = io.open("demo/transcript.txt", encoding="utf-8").read()


def block(command):
    start = t.index("$ " + command + "\n") + len(command) + 3
    end = t.index("# exit code", start)
    body = t[start:end].rstrip("\n").split("\n")
    seconds = re.match(r"# exit code \d+, (\d+) s", t[end:]).group(1)
    return body, seconds


def find(path, needle):
    for number, text in enumerate(io.open(path, encoding="utf-8").read().splitlines(), 1):
        if needle in text:
            return number
    raise SystemExit("not found: " + needle)


pytest_out = subprocess.run(
    [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"],
    capture_output=True, text=True).stdout.strip().split("\n")
pytest_count = re.search(r"(\d+) passed", pytest_out[-1]).group(1)
assert " failed" not in pytest_out[-1] and " error" not in pytest_out[-1], pytest_out
report2 = io.open("samples/report2.md", encoding="utf-8").read().split("\n")
report5 = io.open("samples/report5.md", encoding="utf-8").read().rstrip("\n").split("\n")
readme = io.open("README.md", encoding="utf-8").read()
learned = re.findall(r"^(\d+)\. \*\*(.+?)\*\*", readme, flags=re.M)
assert len(learned) == 8, len(learned)

# ---- scene 1 ----
starts.append(sum(seconds for _, seconds in frames))
card("repro-check", [("Pre-flight a bug report before you file it.", FG),
                     ("", FG),
                     ("Cortensor Hackathon #5  ·  OpenMinion SDK 0.1.25", GREY)], 6)
card("", [("Cortensor Hackathon #5 asks builders to test OpenMinion", FG),
          ("and report what breaks.", FG),
          ("", FG),
          ("repro-check reads a draft bug report before it is filed:", WHITE),
          ("   1.  Is it complete?  steps, expected, actual, evidence, version", GREEN),
          ("   2.  Has someone already reported it?", GREEN),
          ("", FG),
          ("One OpenMinion Agent, one turn, two tools.", GREY)], 10)

# ---- scene 2: report2 -> #719 ----
starts.append(sum(seconds for _, seconds in frames))
head2 = [piece for line in report2 for piece in wrap(line)][: ROWS - 1]
play("type samples\\report2.md", head2,
     ["This draft is a real bug I hit on the first day of building. I wrote it up as a new report."], [8])
out, sec = block("python repro_check.py samples/report2.md")
play("python repro_check.py samples/report2.md", out,
     ["The agent searched the repository's issues and found #719, which describes the same failure. "
      "Each \"yes\" in the checklist shows the passage the model copied from the draft.",
      "Verdict: likely duplicate. I did not file it. I added what I had measured as a comment on #719 instead."],
     [11, 7], wait=sec)

# ---- scene 3: 503 -> #717, #759 ----
starts.append(sum(seconds for _, seconds in frames))
out, sec = block("python repro/provider_503.py 503")
play("python repro/provider_503.py 503", out,
     ["My second finding: when the provider answers 503, one \"doctor --check-turn\" sends nine requests in "
      "under four seconds. I had searched the issues by hand twice, seen #717, judged it different, and missed #759."], [10], wait=sec)
out, sec = block("python repro_check.py samples/report3.md")
play("python repro_check.py samples/report3.md", out,
     ["The agent's keywords matched only two issues. The tool then adds issues that match any of the keywords, "
      "and two of those, #717 and #759, already describe this retry schedule.",
      "The model itself said \"ready\". The application changed the verdict, because the model listed issues "
      "the search had returned. I read both issues. They cover it, so I did not file this one either."],
     [11, 10], wait=sec)

# ---- scene 4: config path -> ready ----
starts.append(sum(seconds for _, seconds in frames))
out, sec = block("python repro/setup_config_path.py")
play("python repro/setup_config_path.py", out,
     ["The third finding: \"setup --no-chat\" writes the config into the current directory. "
      "The getting-started document names the home directory."], [9], wait=sec)
out, sec = block("python repro_check.py samples/report4.md")
play("python repro_check.py samples/report4.md", out,
     ["A complete draft of that finding. Five passages found in the draft, one search, no duplicate among "
      "the results. Verdict: ready. It is now filed as openminion issue #976."], [11], wait=sec)

# ---- scene 5: careless draft ----
starts.append(sum(seconds for _, seconds in frames))
play("type samples\\report5.md", [piece for line in report5 for piece in wrap(line)],
     ["The same finding, written carelessly: no version and no expected result."], [7])
out, sec = block("python repro_check.py samples/report5.md")
play("python repro_check.py samples/report5.md", out,
     ["For \"expected\" the model offered a sentence that is not in the draft, so the application counted it as NO. "
      "Verdict: needs work.",
      "A limit, stated in the README: on this small model the same draft was wrongly judged \"ready\" in two of "
      "four runs, when the model pointed at a sentence that is in the draft but is not an expected result."],
     [9, 10], wait=sec)

# ---- scene 6: code ----
starts.append(sum(seconds for _, seconds in frames))
code("repro_check.py", find("repro_check.py", "# Main turn: two tools"), 20,
     "One turn, one OpenMinion Agent, two tools. The first call is forced to be the search: the runtime attaches "
     "its own task_update argument to the model's first response in a turn, and the small models I used filled it wrongly on a tool "
     "with many arguments.", 11, mark=("forced_tools", "tools=[search_issues, submit_verdict]"))
code("repro_check.py", find("repro_check.py", "def verify_quotes"), 10,
     "The model copies passages. The application checks that each passage is really in the draft, "
     "and one passage proves only one item.", 8, mark=("def verify_quotes",))
code("repro_check.py", find("repro_check.py", "def settle"), 14,
     "The application owns the final verdict: issue numbers must come from the search results, and \"ready\" "
     "does not survive a failed core check or a confirmed duplicate.", 9, mark=("def settle",))

# ---- scene 7: tests ----
starts.append(sum(seconds for _, seconds in frames))
play("python -m pytest tests -q", pytest_out,
     [f"{pytest_count} tests for the application's rules. No model, no network."], [6])

# ---- scene 8: what I learned ----
starts.append(sum(seconds for _, seconds in frames))
img, d = base("Eight things I learned about the SDK. Each has a script or a recorded run behind it, in the README.")
d.text((X0, Y0), "README.md  ·  What I learned", font=MONOB, fill=GREY)
y = Y0 + 2 * LH
for number, text in learned:
    pieces = textwrap.wrap(text.replace("`", ""), COLS - 6)
    for index, piece in enumerate(pieces):
        d.text((X0, y), (f"{number}.  " if index == 0 else "    ") + piece, font=MONO, fill=FG)
        y += LH
    y += 10
assert y < 596, y
save(img, 14)
card("repro-check", [("github.com/run58669-maker/repro-check", CYAN),
                     ("", FG),
                     ("Filed from this work:  openminion/openminion#976", FG),
                     ("Comments with measurements:  #719, #759", FG),
                     ("", FG),
                     ("MIT  ·  openminion==0.1.25", GREY)], 7)

# ---- encode ----
with io.open(os.path.join(OUT, "list.txt"), "w", encoding="utf-8", newline="\n") as fh:
    for name, seconds in frames:
        fh.write(f"file '{name}'\nduration {seconds}\n")
    fh.write(f"file '{frames[-1][0]}'\n")
total = sum(seconds for _, seconds in frames)
print("frames", len(frames), "seconds", round(total, 1), "rows", ROWS, "cols", COLS)
print("scene starts", [f"{int(t // 60)}:{int(t % 60):02d}" for t in starts])
result = subprocess.run(
    ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
     "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
     "-threads", "2", "-movflags", "+faststart", "../../docs/demo.mp4"],
    cwd=OUT, capture_output=True, text=True)
print("ffmpeg", result.returncode, result.stderr[-400:])
