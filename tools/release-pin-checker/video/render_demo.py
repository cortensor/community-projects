"""Render the demo video from the real run output in runs/ and reports/ (no screen capture, no voice).

Each run scene replays a real transcript: stdout on the left, the OpenMinion session events of the same run on the
right, both at their recorded offsets (sped up, and the speed is shown on screen).

Run:  python video/render_demo.py <frames-dir> <out.mp4>      needs Pillow and ffmpeg on PATH
"""
from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = Path("C:/Windows/Fonts")
W, H = 1920, 1080
BG, PANEL, BORDER = "#0b0f14", "#11161d", "#2a3340"
TEXT, DIM, GREEN, RED, YELLOW, BLUE, PURPLE = "#d7dde5", "#7d8896", "#3fb950", "#f85149", "#d29922", "#58a6ff", "#bc8cff"


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


MONO, MONO_S, MONO_L = font("CascadiaMono.ttf", 22), font("CascadiaMono.ttf", 19), font("CascadiaMono.ttf", 26)
UI, UI_B, UI_S, UI_XL = font("segoeui.ttf", 32), font("segoeuib.ttf", 34), font("segoeui.ttf", 22), font("segoeuib.ttf", 64)
CHAR_W = MONO.getlength("M")
CHAR_W_S = MONO_S.getlength("M")


class Movie:
    def __init__(self, frames: Path):
        self.dir = frames
        self.dir.mkdir(parents=True, exist_ok=True)
        self.items: list[tuple[Path, float]] = []

    def add(self, img: Image.Image, seconds: float) -> None:
        if self.items and seconds <= 0:
            return
        p = self.dir / f"f{len(self.items):05d}.png"
        img.save(p, compress_level=1)
        self.items.append((p, seconds))

    def total(self) -> float:
        return sum(max(1, round(s * 30)) / 30 for _, s in self.items)

    def write(self, out: Path) -> None:
        # Each unique frame is piped to ffmpeg as PNG, repeated for its duration at 30 fps: exact timing.
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", "30", "-c:v", "png", "-i", "-",
               "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-r", "30",
               "-movflags", "+faststart", str(out)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for p, s in self.items:
            data = p.read_bytes()
            for _ in range(max(1, round(s * 30))):
                proc.stdin.write(data)
        proc.stdin.close()
        if proc.wait() != 0:
            raise SystemExit("ffmpeg failed")


def base(caption: str = "") -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((40, 22), "Release Pin Checker  |  OpenMinion 0.1 agent  |  Cortensor Hackathon #5", font=UI_S, fill=DIM)
    note = "Rendered from the real run output of 17 Dec 2026 (repo: runs/, reports/). No voice."
    d.text((W - 40 - UI_S.getlength(note), 22), note, font=UI_S, fill=DIM)
    if caption:
        lines = textwrap.wrap(caption, 100)
        top = H - 30 - 46 * len(lines)
        d.rectangle((0, top - 18, W, H), fill="#05080b")
        for i, line in enumerate(lines):
            d.text(((W - UI.getlength(line)) / 2, top + i * 46), line, font=UI, fill=TEXT)
    return img, d


def color_for(line: str) -> str:
    if "Verdict: FAIL" in line or "FAILED" in line:
        return RED
    if "Verdict: PASS" in line:
        return GREEN
    if line.startswith(("run error:", "note:")) or "closure judgment unavailable" in line:
        return YELLOW
    if line.startswith(("session:", "report:", "exit=")):
        return BLUE
    if line.startswith("release-pin-agent>"):
        return TEXT
    return TEXT


def wrap(line: str, cols: int) -> list[str]:
    return textwrap.wrap(line, cols, replace_whitespace=False, drop_whitespace=False, break_long_words=True) or [""]


def panel(d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], title: str, lines: list[str], fnt, cw: float,
          lh: int, colorize=color_for) -> None:
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, 10, fill=PANEL, outline=BORDER, width=2)
    d.rectangle((x0 + 2, y0 + 2, x1 - 2, y0 + 40), fill="#161c25")
    for i, c in enumerate((RED, YELLOW, GREEN)):
        d.ellipse((x0 + 16 + i * 24, y0 + 14, x0 + 30 + i * 24, y0 + 28), fill=c)
    d.text((x0 + 100, y0 + 9), title, font=UI_S, fill=DIM)
    cols = int((x1 - x0 - 40) / cw)
    rows = []
    for line in lines:
        col = colorize(line)
        rows += [(part, col) for part in wrap(line, cols)]
    fit = (y1 - y0 - 60) // lh
    for i, (part, col) in enumerate(rows[-fit:]):
        d.text((x0 + 20, y0 + 52 + i * lh), part, font=fnt, fill=col)


def card(movie: Movie, title: str, body: list[str], caption: str, seconds: float, mono: bool = True) -> None:
    img, d = base(caption)
    d.text((80, 90), title, font=UI_B, fill=TEXT)
    y = 160
    for line in body:
        col = RED if "FAIL" in line or "poisoned" in line else GREEN if line.strip().startswith(("2 OK", "3 OK")) else TEXT
        if line.startswith("#"):
            d.text((80, y), line[1:].strip(), font=UI_B, fill=BLUE)
            y += 50
            continue
        d.text((80, y), line, font=MONO_L if mono else UI, fill=col)
        y += 38 if mono else 46
    movie.add(img, seconds)


def parse_run(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = re.search(r"start (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", lines[0]).group(1)
    exit_line = lines[-1]
    elapsed = int(re.search(r"elapsed=(\d+)s", exit_line).group(1))
    return {"start": datetime.fromisoformat(start), "cmd": lines[1][2:], "out": lines[2:-1], "exit": exit_line,
            "elapsed": elapsed}


def parse_timeline(path: Path, turn: int) -> tuple[datetime, list[tuple[float, str]]]:
    events, current, t0 = [], 0, None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"--- turn (\d+) at (\S+) UTC", line)
        if m:
            current = int(m.group(1))
            if current == turn:
                t0 = datetime.fromisoformat(m.group(2))
            continue
        m = re.match(r"\+\s*([\d.]+)s (.*)", line)
        if m and current == turn:
            text = re.sub(r"\s+", " ", m.group(2))
            text = re.sub(r"\{.*", "{...}", text)
            events.append((float(m.group(1)), f"+{float(m.group(1)):5.1f}s {text}"))
    return t0, events


def ev_color(line: str) -> str:
    if "FAILED" in line:
        return RED
    if "tool call" in line or "tool done" in line:
        return GREEN
    if "policy" in line:
        return PURPLE
    if "closure" in line:
        return YELLOW
    return TEXT


def run_scene(movie: Movie, run: Path, timeline: Path, turn: int, speed: float, cap_live: str, cap_done: str,
              hold: float, utc_offset_h: int = 4) -> None:
    r = parse_run(run)
    t0, events = parse_timeline(timeline, turn)
    start_utc = r["start"] - timedelta(hours=utc_offset_h)
    startup = (t0 - start_utc).total_seconds()
    prompt = "release-pin-agent> "
    term_box, ev_box = (30, 70, 1160, 930), (1180, 70, 1890, 930)
    header = [f"# {start_utc:%Y-%m-%d %H:%M:%S} UTC | openminion 0.1.27 | qwen/qwen3-4b via LM Studio"]

    def frame(term: list[str], shown: list[str], caption: str, clock: str = "") -> Image.Image:
        img, d = base(caption)
        panel(d, term_box, "terminal (stdout of agent.py)", term, MONO, CHAR_W, 30)
        panel(d, ev_box, "OpenMinion session events, same run (sessions.db)", shown, MONO_S, CHAR_W_S, 27, ev_color)
        if clock:
            d.text((term_box[2] - 20 - UI_S.getlength(clock), term_box[1] + 9), clock, font=UI_S, fill=YELLOW)
        return img

    for n in range(0, len(r["cmd"]) + 1, 4):
        movie.add(frame(header + [prompt + r["cmd"][:n] + "_"], [], cap_live), 0.07)
    movie.add(frame(header + [prompt + r["cmd"]], [], cap_live), 0.5)
    ticks = sorted({e for e in range(0, r["elapsed"] + 1)} | {int(startup + t) for t, _ in events})
    for sec in ticks:
        shown = [txt for t, txt in events if startup + t <= sec]
        clock = f"running {sec:3d} s (real time)  |  replay x{speed:g}"
        nxt = next((s for s in ticks if s > sec), r["elapsed"])
        movie.add(frame(header + [prompt + r["cmd"], "", "(waiting for the agent)"], shown, cap_live, clock), (nxt - sec) / speed)
    shown = [txt for _, txt in events]
    out = header + [prompt + r["cmd"]] + r["out"] + [r["exit"]]
    movie.add(frame(out, shown, cap_done, f"finished in {r['elapsed']} s"), hold)


def report_scene(movie: Movie, path: Path, caption: str, seconds: float) -> None:
    img, d = base(caption)
    lines = path.read_text(encoding="utf-8").splitlines()

    def col(line: str) -> str:
        if line.startswith("#"):
            return BLUE
        if "**not pinned**" in line or "Verdict: FAIL" in line:
            return RED
        if "Verdict: PASS" in line:
            return GREEN
        if "added by the checker" in line:
            return YELLOW
        if "not used here" in line:
            return DIM
        return TEXT

    panel(d, (30, 70, 1890, 930), f"reports/{path.name}", lines, MONO, CHAR_W, 31, col)
    movie.add(img, seconds)


def main(frames: Path, out: Path) -> None:
    m = Movie(frames)
    runs = ROOT / "runs"
    card(m, "Release Pin Checker", [
        "#Before you ship: does every build path verify the binaries it downloads?",
        "",
        "An OpenMinion 0.1 agent on a local 4B model (qwen3-4b via LM Studio).",
        "",
        "Input:  a GitHub release (producer + tag) and a project (consumer + ref)",
        "Output: verdict, release digests vs. pins, every download without a checksum check",
        "",
        "Cortensor Hackathon #5  |  github.com/emilhuseyn/release-pin-agent",
    ], "A real gap found in the Gonka chain's build, and a real OpenMinion session bug found while building it.", 9)
    card(m, "How it works", [
        "user: producer repo + tag, consumer repo + ref",
        "  -> OpenMinion Agent (local qwen/qwen3-4b, openai adapter -> LM Studio)",
        "       tool check_release_pins   READ_ONLY: GitHub digests, 200 build files,",
        "                                 every curl/wget of the release, checksum check or not",
        "       tool write_report         verdict + tables rendered by code from the scan;",
        "                                 the model writes only the fix bullets",
        "  -> agent.py prints the verdict read back from the report file",
        "",
        "#Code owns the facts. The model plans the tool calls and explains.",
    ], "Two plain Python functions with @tool(min_scope=\"READ_ONLY\"): the action policy runs them without a prompt.", 13)
    run_scene(m, runs / "run1.txt", runs / "run1-timeline.txt", 1, 2,
              "Run 1: a real Gonka commit (aa3c763) and the gonka-ai/wasmvm v2.2.10-gonka.1 release.",
              "Both tools finished and the report is on disk, but OpenMinion's closure judge failed afterwards "
              "(openminion#1119). The agent says so and exits 1.", 8)
    run_scene(m, runs / "run1-retry.txt", runs / "run1-timeline.txt", 2, 3,
              "Re-run of the same check: the durable session continues (turn 2).",
              "The model's summary lists 3 unchecked downloads. The scan found 4, and the verdict line is read "
              "from the report, which code wrote.", 9)
    report_scene(m, ROOT / "reports" / "gonka-aa3c763ab814.md",
                 "FAIL: the Darwin archive has no pin and four Makefile downloads skip the check. The model missed "
                 "Makefile:297; the checker added it, marked.", 13)
    run_scene(m, runs / "run2.txt", runs / "run2-timeline.txt", 1, 3,
              "Run 2: head of the fix PR gonka-ai/gonka#2291, since rebased onto CosmWasm/wasmvm v2.2.11.",
              "PASS: every asset the build downloads is pinned, and every download is checked.", 6)
    report_scene(m, ROOT / "reports" / "gonka-f1c5b1207134.md",
                 "Release assets the build never downloads (.so, .dylib, checksums.txt) are marked 'not used here'.", 9)
    card(m, "Building blocks: the bug we reported", [
        "openminion/openminion#797   reported by us, confirmed by a maintainer 19 Nov 2026",
        "  0.1.23: a turn timeout during a tool call poisoned the session:",
        "          every later run -> 'Tool transcript invariant failed'",
        "  fix:    openminion#801 by LBCron (not us), merged into dev as a71db39",
        "",
        "  re-test on 0.1.27, same session (runs/repro-797-on-0.1.27.txt):",
        "    1 TurnTimeoutError: Turn execution timed out after 20.00 seconds.",
        "    2 OK: openminion: hello",
        "    3 OK: openminion: again",
        "  left over: recovery_failed ... sqlite3.ProgrammingError (closed database)",
    ], "Steps, expected and actual behaviour, and evidence are in the README.", 14)
    card(m, "What we learned", [
        "1. Let code own the facts. The 4B model miscounted; the report did not.",
        "2. A two-tool turn costs 6-7 model calls. Fact extraction, the freshness",
        "   classifier and the closure judge took 15-21 s of a 32-45 s turn.",
        "3. The closure judge voided 4 of 15 finished turns (openminion#1119, #1152),",
        "   and run_state still said 'completed' (#1207).",
        "4. Network tools need runtime.chat_turn_timeout_seconds raised; the timeout",
        "   error does not name the key.",
    ], "Each point comes with the evidence and a concrete suggestion in the README.", 14)
    card(m, "Try it", [
        "pip install openminion==0.1.27",
        "lms server start && lms load qwen/qwen3-4b",
        "python agent.py gonka-ai/wasmvm v2.2.10-gonka.1 gonka-ai/gonka \\",
        "                aa3c763ab814aa1af9694de76df6fe7dabd3ef50",
        "",
        "github.com/emilhuseyn/release-pin-agent",
    ], "Code, reports, run transcripts and the SDK event logs are in the repo.", 7)
    print(f"{len(m.items)} frames, {m.total():.1f} s")
    m.write(out)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
