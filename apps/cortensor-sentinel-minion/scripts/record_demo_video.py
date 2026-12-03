"""Synthesize 1080p narrated walkthrough video for CortensorSentinel (OpenMinion 0.1.25)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re
import shutil
import subprocess
import time

import aiohttp
import edge_tts
import imageio_ffmpeg
from playwright.async_api import async_playwright

# Windows aiodns workaround
aiohttp.resolver.DefaultResolver = aiohttp.resolver.ThreadedResolver
aiohttp.connector.DefaultResolver = aiohttp.resolver.ThreadedResolver

ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT / "docs"
TMP_DIR = ROOT / ".openminion" / "video_tmp"

NARRATION_TEXT = (
    "Welcome to CortensorSentinel, an autonomous router and RPC reliability workbench built on the "
    "OpenMinion zero point one point two five Python SDK for Cortensor Hackathon five. "
    "CortensorSentinel runs a shared APIRuntime with typed OpenMinion tools that probe live Arbitrum Sepolia "
    "and Base Sepolia JSON RPC nodes alongside Cortensor router health endpoints, hashing every response "
    "into a canonical SHA two fifty six digest stored in SQLite. "
    "When our canary router degrades, OpenMinion's PolicyCtl classifies stage failover plan as a destructive "
    "tool and triggers an operator approval callback before writing a signed failover plan to disk. "
    "Next, a bounded OpenMinion subagent independently audits the telemetry digest with strict transcript "
    "isolation, followed by multi turn session follow up on a deterministic SHA two fifty six session ID. "
    "We also built a six probe SDK verification suite that reproduced a shared runtime tool registration "
    "collision in Agent dot register tools for run, which we reported in OpenMinion issue nine seven three "
    "and fixed upstream in pull request nine seven four. Thank you for watching."
)


async def generate_narration(mp3_path: Path) -> float:
    comm = edge_tts.Communicate(NARRATION_TEXT, voice="en-US-GuyNeural", rate="+4%")
    await comm.save(str(mp3_path))
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    res = subprocess.run(
        [ffmpeg_exe, "-i", str(mp3_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not match:
        return 82.0
    return int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))


async def capture_browser_walkthrough(target_duration_s: float, webm_out: Path) -> None:
    server = subprocess.Popen(
        [
            "python",
            "-m",
            "uvicorn",
            "cortensor_sentinel.server:app",
            "--host",
            "127.0.0.1",
            "--port",
            "18088",
        ],
        cwd=str(ROOT),
        env={**dict(__import__("os").environ), "PYTHONPATH": f"{ROOT / 'src'};{ROOT}"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        await asyncio.sleep(2.5)
        rec_dir = TMP_DIR / "pw_rec"
        if rec_dir.exists():
            shutil.rmtree(rec_dir)
        rec_dir.mkdir(parents=True, exist_ok=True)

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(rec_dir),
                record_video_size={"width": 1920, "height": 1080},
            )
            page = await context.new_page()
            t_start = time.monotonic()

            await page.goto("http://127.0.0.1:18088/", wait_until="networkidle")
            await asyncio.sleep(6.0)

            # Trigger live browser RPC sweep
            btn = page.locator("#live-probe-btn")
            if await btn.count() > 0:
                await btn.hover()
                await asyncio.sleep(1.0)
                await btn.click()
                await asyncio.sleep(6.0)

            # Smooth scroll down to inspect Coordinator synthesis, subagent review, failover artifact & 6 SDK probes
            for step_y in (260, 520, 760, 400, 0):
                await page.evaluate(f"window.scrollTo({{ top: {step_y}, behavior: 'smooth' }});")
                await asyncio.sleep(5.5)

            elapsed = time.monotonic() - t_start
            rem = max(1.5, target_duration_s - elapsed + 1.0)
            await asyncio.sleep(rem)

            video_obj = page.video
            await context.close()
            await browser.close()
            if video_obj is not None:
                raw_video = Path(await video_obj.path())
                shutil.copy2(raw_video, webm_out)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


def mux_mp4(webm_path: Path, mp3_path: Path, out_mp4: Path) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(webm_path),
            "-i",
            str(mp3_path),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-shortest",
            str(out_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def main() -> None:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    mp3_path = TMP_DIR / "narration.mp3"
    webm_path = TMP_DIR / "walkthrough.webm"
    out_mp4 = DOCS_DIR / "cortensor_sentinel_demo_1080p.mp4"

    dur = await generate_narration(mp3_path)
    print(f"Generated narration ({dur:.1f}s)", flush=True)
    await capture_browser_walkthrough(dur, webm_path)
    mux_mp4(webm_path, mp3_path, out_mp4)
    print(f"Muxed 1080p MP4: {out_mp4} ({out_mp4.stat().st_size / 1e6:.2f} MB)", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
