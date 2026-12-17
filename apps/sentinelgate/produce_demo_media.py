"""Automated Media Producer for SentinelGate (Cortensor Hackathon #5).

1. Captures 5 crisp 1440x900 gallery screenshots from the live SentinelGate web app
   using headless Chrome (--headless=new).
2. Synthesizes crisp neural voiceover tracks per scene with edge-tts.
3. Composes 1280x720 frames with an opaque 84px lower-third caption bar (Pillow).
4. Encodes a single-pass unified H.264/AAC MP4 (media/sentinelgate_demo.mp4) via imageio-ffmpeg.
"""

from __future__ import annotations

import asyncio
import math
import subprocess
import sys
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
MEDIA_DIR = ROOT / "media"
SHOTS_DIR = MEDIA_DIR / "screenshots"
FRAMES_DIR = MEDIA_DIR / "frames"
AUDIO_DIR = MEDIA_DIR / "audio"
BASE_URL = "http://127.0.0.1:8080"

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

SCENES = [
    {
        "id": "01_supply_chain_block",
        "query": "?demo=block",
        "title": "01 · Multi-Agent Supply-Chain Block (Risk 100/100)",
        "caption": "OpenMinion 0.1.27 READ_ONLY @tool scanners + subagent() + strict Pydantic ReleaseVerdict.",
        "narration": (
            "Meet SentinelGate, a governed multi-agent release and security gatekeeper built on the "
            "OpenMinion zero point one Python SDK. When a risky billing pull request arrives, our "
            "coordinator runs four deterministic read-only tools, delegates threat modeling to a bounded "
            "subagent, and issues a strict Pydantic BLOCK verdict at risk one hundred out of one hundred."
        ),
    },
    {
        "id": "02_human_approval_modal",
        "query": "?demo=approval_modal",
        "title": "02 · Live WRITE_SAFE Human Approval Gate",
        "caption": "OpenMinion Handoff pauses via approval_callback until the operator chooses Allow Once or Deny.",
        "narration": (
            "Next, a production database migration containing DROP TABLE triggers a governed OpenMinion "
            "Handoff to our remediation engineer. Because staging a patch uses a WRITE SAFE tool, "
            "the agent pauses in real time via approval callback and pops an interactive operator modal "
            "enforcing single-use allow once or fail-closed deny."
        ),
    },
    {
        "id": "03_approved_remediation_patch",
        "query": "?demo=approved_patch",
        "title": "03 · Approved WRITE_SAFE Remediation Artifact",
        "caption": "After operator allow_once, remediation_engineer stages a reviewable patch and persists session_id.",
        "narration": (
            "Once the operator grants allow once, the remediation engineer immediately stages a clean, "
            "reviewable remediation plan and persists the durable SQLite session ID for follow-up questions. "
            "If the operator clicks deny instead, zero bytes are written to disk."
        ),
    },
    {
        "id": "04_clean_release_approve",
        "query": "?demo=clean",
        "title": "04 · Hardened Release Cleared (APPROVE · Risk 0/100)",
        "caption": "Parameterized queries, env-injected secrets, and non-root pinned images pass with zero false positives.",
        "narration": (
            "On a properly hardened release using parameterized queries, environment-injected secrets, "
            "and a pinned non-root container image, SentinelGate clears every deterministic scanner with "
            "zero findings and issues an automated APPROVE verdict."
        ),
    },
    {
        "id": "05_under_the_hood_diagnostics",
        "query": "?demo=hood",
        "title": "05 · Under the Hood & Reproducible OpenMinion Benchmark",
        "caption": "100% gate accuracy, deny enforcement, durable sessions, and honest OpenMinion 0.1.27 feedback.",
        "narration": (
            "Opening the Under the Hood inspector reveals our provider-neutral OpenMinion architecture "
            "and verified evaluation benchmark: one hundred percent gate decision accuracy across live "
            "OpenRouter model runs, strict deny enforcement, durable session continuity, a spec-compliant "
            "OpenMinion skill, and a detailed SDK field report ready for the Cortensor team."
        ),
    },
]


def find_browser() -> str:
    for path in CHROME_CANDIDATES:
        if Path(path).exists():
            return path
    raise RuntimeError("Neither Chrome nor Edge was found for headless screenshot capture.")


def capture_screenshots(browser: str) -> None:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    for sc in SCENES:
        out_png = SHOTS_DIR / f"{sc['id']}.png"
        if out_png.exists() and out_png.stat().st_size > 10_000:
            print(f"Reusing existing {out_png.name} ({out_png.stat().st_size} bytes)", flush=True)
            continue
        url = f"{BASE_URL}/{sc['query']}"
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--window-size=1440,900",
            "--virtual-time-budget=3500",
            f"--screenshot={out_png}",
            url,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if not out_png.exists():
            raise RuntimeError(f"Failed to capture {out_png}: {res.stderr}")
        print(f"Captured {out_png.name} ({out_png.stat().st_size} bytes)", flush=True)


def _synthesize_sapi_wav(text: str, wav_path: Path) -> None:
    """Offline Windows SAPI voiceover synthesis (instant, zero network dependency)."""

    escaped = text.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = 1; "
        f"$s.SetOutputToWaveFile('{wav_path}'); "
        f"$s.Speak('{escaped}'); "
        "$s.Dispose();"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size == 0:
        raise RuntimeError(f"SAPI TTS failed: {res.stderr}")


async def synthesize_voiceovers() -> list[tuple[Path, float]]:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    results: list[tuple[Path, float]] = []
    for sc in SCENES:
        wav_path = AUDIO_DIR / f"{sc['id']}.wav"
        _synthesize_sapi_wav(sc["narration"], wav_path)
        probe = subprocess.run(
            [ffmpeg, "-i", str(wav_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        dur = 12.0
        for line in probe.stderr.splitlines():
            if "Duration:" in line:
                t_str = line.split("Duration:")[1].split(",")[0].strip()
                h, m, s = t_str.split(":")
                dur = int(h) * 3600 + int(m) * 60 + float(s)
                break
        padded_dur = round(dur + 0.8, 2)
        results.append((wav_path, padded_dur))
        print(f"Synthesized {wav_path.name}: {dur:.2f}s (padded {padded_dur:.2f}s)", flush=True)
    return results


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
        if bold
        else [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]
    )
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def compose_frames() -> list[Path]:
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    font_title = _load_font(22, bold=True)
    font_cap = _load_font(16, bold=False)
    font_badge = _load_font(14, bold=True)

    frame_paths: list[Path] = []
    for sc in SCENES:
        src = Image.open(SHOTS_DIR / f"{sc['id']}.png").convert("RGB")
        # Fit app cleanly into 1280x636 above an opaque 84px lower-third bar (1280x720 total)
        canvas = Image.new("RGB", (1280, 720), (8, 12, 18))
        resized = src.resize((1280, 636), Image.Resampling.LANCZOS)
        canvas.paste(resized, (0, 0))

        draw = ImageDraw.Draw(canvas)
        # 100% opaque lower-third bar (y=636..720)
        draw.rectangle([0, 636, 1280, 720], fill=(11, 16, 24))
        # Crisp cyan accent divider
        draw.rectangle([0, 636, 1280, 639], fill=(34, 211, 238))

        draw.text((28, 648), sc["title"], font=font_title, fill=(230, 237, 245))
        draw.text((28, 680), sc["caption"], font=font_cap, fill=(148, 163, 184))

        # Opaque right-aligned badge
        badge_text = "SentinelGate · OpenMinion 0.1.27"
        bx0, by0, bx1, by1 = 980, 656, 1252, 698
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=8, fill=(16, 185, 129))
        draw.text((bx0 + 16, by0 + 12), badge_text, font=font_badge, fill=(4, 16, 25))

        out_frame = FRAMES_DIR / f"{sc['id']}.png"
        canvas.save(out_frame, "PNG")
        frame_paths.append(out_frame)
        print(f"Composed frame {out_frame.name}")
    return frame_paths


def encode_video(frame_paths: list[Path], audio_tracks: list[tuple[Path, float]]) -> Path:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    out_mp4 = MEDIA_DIR / "sentinelgate_demo.mp4"

    cmd = [ffmpeg, "-y"]
    filter_parts: list[str] = []
    concat_inputs: list[str] = []

    for i, (frame, (audio, dur)) in enumerate(zip(frame_paths, audio_tracks)):
        v_idx = i * 2
        a_idx = i * 2 + 1
        cmd.extend(["-loop", "1", "-t", f"{dur:.2f}", "-i", str(frame)])
        cmd.extend(["-i", str(audio)])
        filter_parts.append(
            f"[{v_idx}:v]fps=25,format=yuv420p,setsar=1[v{i}]"
        )
        filter_parts.append(
            f"[{a_idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
            f"apad=whole_dur={dur:.2f},atrim=0:{dur:.2f}[a{i}]"
        )
        concat_inputs.append(f"[v{i}][a{i}]")

    n = len(frame_paths)
    filter_complex = ";".join(filter_parts) + ";" + "".join(concat_inputs) + f"concat=n={n}:v=1:a=1[vout][aout]"

    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
    )
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed:\n{res.stderr[-1500:]}")
    total_dur = sum(d for _, d in audio_tracks)
    print(f"Rendered {out_mp4} ({out_mp4.stat().st_size / 1024 / 1024:.2f} MB, {total_dur:.1f}s)")
    return out_mp4


def main() -> int:
    browser = find_browser()
    print(f"Using headless browser: {browser}")
    capture_screenshots(browser)
    audio_tracks = asyncio.run(synthesize_voiceovers())
    frame_paths = compose_frames()
    encode_video(frame_paths, audio_tracks)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
