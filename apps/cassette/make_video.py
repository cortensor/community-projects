#!/usr/bin/env python3
"""Render the cassette demo video (1920x1080, 30fps) and pipe it to ffmpeg.

Every line shown comes from a real run recorded on 2026-12-08/09 in
work/cassette/runs/ (log files next to the cassettes). Nothing is mocked: the record
run used a local Qwen3-0.6B behind Ollama, the replay run had no model process at all.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
FPS = 30
FONT_DIR = "/usr/local/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf"
MONO = os.path.join(FONT_DIR, "DejaVuSansMono.ttf")
MONO_BOLD = os.path.join(FONT_DIR, "DejaVuSansMono-Bold.ttf")
SANS = os.path.join(FONT_DIR, "DejaVuSans.ttf")
SANS_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")

BG = (10, 14, 20)
PANEL = (16, 22, 31)
PANEL_TOP = (22, 29, 40)
BORDER = (38, 48, 63)
TEXT = (232, 238, 246)
MUTED = (139, 152, 172)
DIM = (98, 110, 129)
GREEN = (52, 226, 154)
AMBER = (255, 190, 74)
RED = (255, 104, 86)
BLUE = (120, 170, 255)

_fonts: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    key = (path, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(path, size)
    return _fonts[key]


@dataclass
class Line:
    text: str
    color: tuple[int, int, int] = TEXT
    delay: float = 0.16
    dim: bool = False


@dataclass
class Scene:
    kind: str
    duration: float
    cmd: str = ""
    lines: list[Line] = field(default_factory=list)
    caption: str = ""
    title: str = ""
    subtitle: str = ""
    footer: str = ""


def wrap(text: str, width: int) -> list[str]:
    words, out, cur = text.split(" "), [], ""
    for word in words:
        candidate = f"{cur} {word}".strip()
        if len(candidate) <= width:
            cur = candidate
        else:
            if cur:
                out.append(cur)
            cur = word if len(word) <= width else word[:width]
    if cur:
        out.append(cur)
    return out or [""]


TERM_X, TERM_Y, TERM_W, TERM_H = 96, 132, 1728, 792
LINE_H = 34
TERM_FONT = font(MONO, 25)
CMD_FONT = font(MONO_BOLD, 25)


def draw_terminal(d: ImageDraw.ImageDraw, scene: Scene, t: float) -> None:
    d.rounded_rectangle([TERM_X, TERM_Y, TERM_X + TERM_W, TERM_Y + TERM_H], 18, fill=PANEL, outline=BORDER, width=2)
    d.rounded_rectangle([TERM_X, TERM_Y, TERM_X + TERM_W, TERM_Y + 54], 18, fill=PANEL_TOP, outline=BORDER, width=2)
    d.rectangle([TERM_X + 2, TERM_Y + 36, TERM_X + TERM_W - 2, TERM_Y + 54], fill=PANEL_TOP)
    for i, color in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        d.ellipse([TERM_X + 22 + i * 26, TERM_Y + 20, TERM_X + 36 + i * 26, TERM_Y + 34], fill=color)
    d.text((TERM_X + TERM_W / 2, TERM_Y + 27), "cassette", font=font(MONO, 20), fill=MUTED, anchor="mm")

    x0, y0 = TERM_X + 40, TERM_Y + 96
    prompt = "$ "
    typed = scene.cmd[: max(0, int((t - 0.6) / 0.013))]
    rows = [typed[i:i + 78] for i in range(0, max(len(typed), 1), 78)] or [""]
    for i, row in enumerate(rows):
        prefix = prompt if i == 0 else "  "
        d.text((x0, y0 + i * LINE_H), prefix + row, font=CMD_FONT, fill=TEXT)
        if i == 0:
            d.text((x0, y0), prompt, font=CMD_FONT, fill=GREEN)
    if int(t * 2) % 2 == 0:
        last = rows[-1]
        cx = x0 + d.textlength((prompt if len(rows) == 1 else "  ") + last, font=CMD_FONT)
        cy = y0 + (len(rows) - 1) * LINE_H
        d.rectangle([cx + 2, cy - 2, cx + 14, cy + 26], fill=GREEN)

    cmd_rows = max(1, len(range(0, max(len(scene.cmd), 1), 78)))
    y = y0 + LINE_H * (cmd_rows + 1) + 18
    appears = 0.6 + len(scene.cmd) * 0.013 + 0.35
    shown = 0
    for line in scene.lines:
        appears += line.delay
        if t < appears:
            break
        alpha = min(1.0, (t - appears) / 0.25)
        color = tuple(int(c * (0.45 + 0.55 * alpha)) for c in line.color)
        for row in wrap(line.text, 96):
            if y > TERM_Y + TERM_H - 40:
                return
            d.text((x0, y), row, font=TERM_FONT, fill=color)
            y += LINE_H
            shown += 1
    _ = shown


def draw_caption(d: ImageDraw.ImageDraw, scene: Scene) -> None:
    if not scene.caption:
        return
    d.rounded_rectangle([TERM_X, TERM_Y + TERM_H + 26, TERM_X + TERM_W, TERM_Y + TERM_H + 92], 14, fill=PANEL, outline=BORDER, width=1)
    d.text((TERM_X + 28, TERM_Y + TERM_H + 59), scene.caption, font=font(SANS, 27), fill=MUTED, anchor="lm")


def draw_title(d: ImageDraw.ImageDraw, scene: Scene, t: float) -> None:
    d.text((W / 2, 360), scene.title, font=font(MONO_BOLD, 128), fill=TEXT, anchor="mm")
    d.text((W / 2, 470), scene.subtitle, font=font(SANS, 40), fill=GREEN, anchor="mm")
    for i, row in enumerate(wrap(scene.footer, 74)):
        d.text((W / 2, 560 + i * 46), row, font=font(SANS, 30), fill=MUTED, anchor="mm")
    d.line([(W / 2 - 90, 620), (W / 2 + 90, 620)], fill=BORDER, width=2)


def draw_closing(d: ImageDraw.ImageDraw, scene: Scene, t: float) -> None:
    d.text((W / 2, 210), scene.title, font=font(SANS_BOLD, 54), fill=TEXT, anchor="mm")
    d.rounded_rectangle([180, 300, 1740, 860], 18, fill=PANEL, outline=BORDER, width=2)
    y = 350
    for line in scene.lines:
        d.text((230, y), line.text, font=font(MONO, 26), fill=line.color)
        y += 38
    d.text((W / 2, 940), scene.footer, font=font(SANS, 28), fill=MUTED, anchor="mm")


def build_scenes() -> list[Scene]:
    intro = Scene(
        kind="title",
        duration=11,
        title="cassette",
        subtitle="record once. replay forever.",
        footer="Deterministic tests for OpenMinion agents: record a real model run, replay it in CI with no model, "
               "and fail the build when a prompt drifts.",
    )

    rec = Scene(
        kind="terminal",
        duration=34,
        cmd='python -m cassette record --dir runs/demo -- python -m openminion run "In one sentence: why does a connection pool exhaustion error happen?"',
        caption="record · local Qwen3-0.6B behind Ollama · 3 model calls captured",
        lines=[
            Line("openminion: a connection pool exhaustion error occurs when a tool or library is unable to", delay=3.2),
            Line("handle a large number of connections, leading to a pool becoming full and eventually failing.", delay=0.05),
            Line("", delay=0.3),
            Line("[record] exit=0 model_calls=3 recorded=3 misses=0 seconds=51.33 output_sha256=db1f4a93c5d9f1cf", GREEN, 0.5),
        ],
    )

    rep = Scene(
        kind="terminal",
        duration=32,
        cmd='python -m cassette replay --dir runs/demo -- python -m openminion run "In one sentence: why does a connection pool exhaustion error happen?"',
        caption="replay · no model process running · the recorded answer is served in order",
        lines=[
            Line("openminion: a connection pool exhaustion error occurs when a tool or library is unable to", delay=3.2),
            Line("handle a large number of connections, leading to a pool becoming full and eventually failing.", delay=0.05),
            Line("", delay=0.3),
            Line("[replay] exit=0 model_calls=3 recorded=3 misses=0 seconds=21.27 output_sha256=db1f4a93c5d9f1cf", GREEN, 0.5),
            Line("", delay=0.4),
            Line("same answer, same hash, no provider, no network", MUTED, 0.6),
        ],
    )

    cmp_scene = Scene(
        kind="terminal",
        duration=26,
        cmd="python -m cassette compare runs/demo runs/demo-replay",
        caption="compare · two runs, one hash",
        lines=[
            Line("A: runs/demo  mode=record calls=3 seconds=51.332 sha=db1f4a93c5d9f1cf", delay=1.4),
            Line("B: runs/demo-replay  mode=replay calls=3 seconds=21.267 sha=db1f4a93c5d9f1cf", delay=0.2),
            Line("identical output: yes", GREEN, 0.2),
            Line("replay speedup: 2.4x", TEXT, 0.2),
            Line("requests: A=3 B=0", TEXT, 0.2),
        ],
    )

    drift = Scene(
        kind="terminal",
        duration=36,
        cmd='python -m cassette replay --dir runs/demo --strict -- python -m openminion run "In one sentence: why do database deadlocks happen?"',
        caption="strict replay · one edited prompt breaks the build, with the diff that caused it",
        lines=[
            Line("  ~ drift at request 1: first divergence at message[0] (user):", AMBER, 3.0),
            Line("", delay=0.2),
            Line("  cassette miss: prompt drift at request 1: first divergence at message[0] (user):", RED, 0.6),
            Line("    recorded: In one sentence: why does a connection pool exhaustion error happen?", DIM, 0.3),
            Line("    replay:   In one sentence: why do database deadlocks happen?", DIM, 0.3),
            Line("", delay=0.3),
            Line("[replay] exit=2 model_calls=12 recorded=3 misses=15 seconds=25.80 output_sha256=9ec52d71be8a54bd", RED, 0.5),
        ],
    )

    inspect = Scene(
        kind="terminal",
        duration=24,
        cmd="python -m cassette inspect runs/triage-c",
        caption="the same cassette around a tool-using agent: 8 requests, tools and all",
        lines=[
            Line("[0] 5aaf31cd2482 messages=4 -> text answer", delay=1.2),
            Line('[1] 0b812a2fa5cb messages=4 -> get_alert({"alert_id": "A-1042"}), read_logs({"service": "checkout-api"})', BLUE, 0.3),
            Line("[2] ef6b9a1e0c04 messages=4 -> text answer", delay=0.2),
            Line("[3] b70ffd178673 messages=8 -> text answer", delay=0.2),
            Line("[4] b70ffd178673 messages=8 -> text answer", delay=0.2),
            Line("[5] 9fe34cad077f messages=4 -> text answer", delay=0.2),
            Line("[6] dc0ddf30dcbe messages=4 -> text answer", delay=0.2),
            Line("[7] 54e04eb6a5bc messages=7 -> text answer", delay=0.2),
        ],
    )

    closing = Scene(
        kind="closing",
        duration=20,
        title="what is in the repository",
        footer="python -m unittest discover -s tests  ·  7 tests, no network, no model",
        lines=[
            Line("cassette/proxy.py    record + replay servers for /api/chat (Ollama and OpenAI shapes)", TEXT),
            Line("cassette/store.py    cassette format, masked request keys, drift explanation", TEXT),
            Line("cassette/cli.py      record · replay · compare · diff · inspect", TEXT),
            Line("agent/opsbrief.py    the OpenMinion agent the cassette was recorded around", TEXT),
            Line("tests/               7 tests: masking, round trip, drift, strict mode, exhaustion", TEXT),
            Line("", TEXT),
            Line("record: real model, real tools, ~51s per question on 4 CPU cores", MUTED),
            Line("replay: no model, same bytes, usable in CI", GREEN),
        ],
    )
    return [intro, rec, rep, cmp_scene, drift, inspect, closing]


def render(out_path: str) -> None:
    scenes = build_scenes()
    total = sum(s.duration for s in scenes)
    frames = int(total * FPS)
    cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None

    starts = []
    acc = 0.0
    for scene in scenes:
        starts.append(acc)
        acc += scene.duration

    for index in range(frames):
        t = index / FPS
        # background
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        for y in range(0, H, 4):
            shade = int(4 * (y / H))
            d.line([(0, y), (W, y)], fill=(BG[0] + shade // 2, BG[1] + shade // 2, BG[2] + shade))
        # progress dots
        for i, scene in enumerate(scenes):
            x = 96 + i * 26
            active = starts[i] <= t < starts[i] + scene.duration
            d.ellipse([x, 60, x + 10, 70], fill=GREEN if active else BORDER)

        scene_idx = 0
        for i, start in enumerate(starts):
            if t >= start:
                scene_idx = i
        scene = scenes[scene_idx]
        local = t - starts[scene_idx]
        if scene.kind == "title":
            draw_title(d, scene, local)
        elif scene.kind == "closing":
            draw_closing(d, scene, local)
        else:
            draw_terminal(d, scene, local)
            draw_caption(d, scene)
        d.text((W - 96, 65), f"{int(t // 60)}:{int(t % 60):02d}", font=font(MONO, 22), fill=DIM, anchor="rm")

        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    proc.wait()
    print(f"wrote {out_path} ({total:.0f}s, {frames} frames)")


if __name__ == "__main__":
    render(sys.argv[1] if len(sys.argv) > 1 else "cassette_demo.mp4")
