"""Synthesize natural developer voiceover and word-level timeline via edge-tts."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import wave

import edge_tts
import imageio_ffmpeg

PRIMARY_VOICE = "en-US-BrianMultilingualNeural"
FALLBACK_VOICE = "en-US-BrianNeural"
ROOT_DIR = Path(__file__).resolve().parents[1]
AUDIO_DIR = ROOT_DIR / "demo_video" / "audio"


@dataclass(frozen=True)
class BeatSpec:
    beat_id: str
    scene: str
    text: str
    rate: str
    pitch: str
    pause_after_sec: float


BEATS: tuple[BeatSpec, ...] = (
    BeatSpec(
        beat_id="beat_01",
        scene="scene_1_intro",
        text=(
            "Most of the time our tests only cover the happy path, and then something breaks in prod "
            "at 2 A.M. because of a null webhook, an empty cart, or a race condition."
        ),
        rate="+0%",
        pitch="+0Hz",
        pause_after_sec=0.35,
    ),
    BeatSpec(
        beat_id="beat_02",
        scene="scene_1_intro",
        text=(
            "So I built PreMortemMinion on the OpenMinion Python SDK. It's a small three-agent swarm "
            "that tries to break your service locally, patches what it finds, and proves the fixes actually hold."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.45,
    ),
    BeatSpec(
        beat_id="beat_03",
        scene="scene_2_target",
        text=(
            "To test it out, I put together a local billing API called PulsePay "
            "with four pretty realistic bugs tucked inside."
        ),
        rate="+0%",
        pitch="+0Hz",
        pause_after_sec=0.30,
    ),
    BeatSpec(
        beat_id="beat_04",
        scene="scene_2_target",
        text=(
            "There's an empty cart that divides by zero, a null webhook payload that crashes the handler, "
            "a negative refund that adds money instead of subtracting it, and an unlocked idempotency check "
            "that lets concurrent requests double-charge."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.40,
    ),
    BeatSpec(
        beat_id="beat_05",
        scene="scene_3_demo",
        text=(
            "Let's run the swarm with one command. Everything goes through OpenMinion's real APIRuntime, "
            "PolicyCtl, MemoryBundle, and subagent contracts."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.35,
    ),
    BeatSpec(
        beat_id="beat_06",
        scene="scene_3_demo",
        text=(
            "First up, SaboteurMinion runs strictly read-only. It reads through the source file in chunks "
            "and puts together four concrete attack scenarios."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.30,
    ),
    BeatSpec(
        beat_id="beat_07",
        scene="scene_3_demo",
        text=(
            "Next, BreakerMinion hits our fail-closed approval gate, fires live requests and race bursts "
            "at an isolated copy of the app, and reproduces all four bugs."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.30,
    ),
    BeatSpec(
        beat_id="beat_08",
        scene="scene_3_demo",
        text=(
            "Then SurgeonMinion pulls that crash evidence out of a portable MemoryBundle, writes a minimal fix "
            "checked with A-S-T parse, and hands off to a bounded re-verify subagent."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.35,
    ),
    BeatSpec(
        beat_id="beat_09",
        scene="scene_3_demo",
        text=(
            "And there's the scorecard: four bugs exploited, zero left after the patch. "
            "Even that triple-charge 200-200-200 race turns into 409, 409, 200."
        ),
        rate="+2%",
        pitch="+0Hz",
        pause_after_sec=0.45,
    ),
    BeatSpec(
        beat_id="beat_10",
        scene="scene_4_report",
        text=(
            "It also writes out a blameless PreMortem report with the exact HTTP requests that broke things, "
            "the patches applied, and runtime telemetry."
        ),
        rate="+0%",
        pitch="+0Hz",
        pause_after_sec=0.30,
    ),
    BeatSpec(
        beat_id="beat_11",
        scene="scene_4_report",
        text=(
            "Ten tool calls, eight approvals granted with zero denials, three MemoryBundle ops, "
            "and two subagent handoffs."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.40,
    ),
    BeatSpec(
        beat_id="beat_12",
        scene="scene_5_findings",
        text=(
            "While pushing OpenMinion 0.1.26 this hard, I also ran into seven real SDK quirks "
            "worth flagging for the maintainers."
        ),
        rate="+0%",
        pitch="+0Hz",
        pause_after_sec=0.30,
    ),
    BeatSpec(
        beat_id="beat_13",
        scene="scene_5_findings",
        text=(
            "Things like missing default configs, Handoff dropping approval callbacks, shared-runtime subagent lockups, "
            "and tool output truncation around twelve hundred characters—all logged with exact file lines and workarounds."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.40,
    ),
    BeatSpec(
        beat_id="beat_14",
        scene="scene_6_tests",
        text=(
            "And on the testing side, the pytest suite checks path-traversal blocking, SSRF rules, "
            "fail-closed approvals, and the full end-to-end run: nine tests passing in twelve seconds."
        ),
        rate="+1%",
        pitch="+0Hz",
        pause_after_sec=0.35,
    ),
    BeatSpec(
        beat_id="beat_15",
        scene="scene_6_outro",
        text=(
            "So yeah, that's PreMortemMinion—break your own app before users do. "
            "The code's up on GitHub if you want to try it on your own services."
        ),
        rate="+0%",
        pitch="+0Hz",
        pause_after_sec=1.00,
    ),
)


async def _stream_once(beat: BeatSpec, voice_name: str, out_mp3: Path) -> list[dict[str, object]]:
    comm = edge_tts.Communicate(
        beat.text,
        voice_name,
        rate=beat.rate,
        pitch=beat.pitch,
        boundary="WordBoundary",
    )
    word_events: list[dict[str, object]] = []
    with out_mp3.open("wb") as fh:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                fh.write(chunk["data"])
            elif ctype == "WordBoundary":
                offset_sec = float(chunk["offset"]) / 10_000_000.0
                dur_sec = float(chunk["duration"]) / 10_000_000.0
                word_events.append(
                    {
                        "word": str(chunk["text"]),
                        "local_start": round(offset_sec, 4),
                        "local_end": round(offset_sec + dur_sec, 4),
                    }
                )
    if out_mp3.stat().st_size == 0:
        raise RuntimeError(f"Empty audio stream returned for {beat.beat_id} with {voice_name}")
    return word_events


async def _synthesize_beat(
    beat: BeatSpec,
    out_mp3: Path,
    preferred_voice: str,
) -> tuple[list[dict[str, object]], str]:
    candidates = [preferred_voice]
    if preferred_voice != FALLBACK_VOICE:
        candidates.append(FALLBACK_VOICE)

    last_exc: Exception | None = None
    for voice_name in candidates:
        for attempt in range(3):
            try:
                words = await _stream_once(beat, voice_name, out_mp3)
                return words, voice_name
            except Exception as exc:
                last_exc = exc
                await asyncio.sleep(0.7 * (attempt + 1))
    assert last_exc is not None
    raise last_exc


def _convert_to_wav_and_measure(ffmpeg_exe: str, mp3_path: Path, wav_path: Path) -> float:
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(mp3_path),
            "-ar",
            "48000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(rate)


def _concat_and_loudnorm(
    ffmpeg_exe: str,
    beat_wavs: list[tuple[Path, float]],
    master_wav: Path,
) -> float:
    sample_rate = 48000
    raw_concat = AUDIO_DIR / "narration_raw.wav"
    with wave.open(str(raw_concat), "wb") as out_wf:
        out_wf.setnchannels(1)
        out_wf.setsampwidth(2)
        out_wf.setframerate(sample_rate)

        # Leading 0.6s studio intro breath
        out_wf.writeframes(b"\x00\x00" * int(0.60 * sample_rate))
        for wav_path, pause_sec in beat_wavs:
            with wave.open(str(wav_path), "rb") as in_wf:
                out_wf.writeframes(in_wf.readframes(in_wf.getnframes()))
            out_wf.writeframes(b"\x00\x00" * int(pause_sec * sample_rate))

    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(raw_concat),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            "48000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(master_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with wave.open(str(master_wav), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


async def main_async() -> None:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    cursor_sec = 0.60  # matches leading silence in _concat_and_loudnorm
    timeline_beats: list[dict[str, object]] = []
    all_words: list[dict[str, object]] = []
    beat_wavs: list[tuple[Path, float]] = []
    active_voice = PRIMARY_VOICE

    for idx, beat in enumerate(BEATS):
        mp3_path = AUDIO_DIR / f"{beat.beat_id}.mp3"
        wav_path = AUDIO_DIR / f"{beat.beat_id}.wav"
        words, used_voice = await _synthesize_beat(beat, mp3_path, active_voice)
        if idx == 0 and used_voice != active_voice:
            print(f"Primary voice {active_voice} unavailable, locked fallback {used_voice}")
        active_voice = used_voice
        dur = _convert_to_wav_and_measure(ffmpeg_exe, mp3_path, wav_path)
        beat_wavs.append((wav_path, beat.pause_after_sec))

        beat_start = cursor_sec
        beat_end = cursor_sec + dur
        global_words = []
        for w in words:
            gw = {
                "word": w["word"],
                "start": round(beat_start + float(w["local_start"]), 4),
                "end": round(beat_start + float(w["local_end"]), 4),
                "beat_id": beat.beat_id,
            }
            global_words.append(gw)
            all_words.append(gw)

        timeline_beats.append(
            {
                "beat_id": beat.beat_id,
                "scene": beat.scene,
                "voice": used_voice,
                "text": beat.text,
                "start_sec": round(beat_start, 4),
                "end_sec": round(beat_end, 4),
                "duration_sec": round(dur, 4),
                "pause_after_sec": beat.pause_after_sec,
                "words": global_words,
            }
        )
        cursor_sec = beat_end + beat.pause_after_sec
        print(f"Synthesized {beat.beat_id} ({used_voice}): {dur:.2f}s ({len(words)} words)")

    master_wav = AUDIO_DIR / "narration_master.wav"
    total_duration = _concat_and_loudnorm(ffmpeg_exe, beat_wavs, master_wav)

    timeline = {
        "voice": active_voice,
        "total_duration_sec": round(total_duration, 4),
        "beats": timeline_beats,
        "words": all_words,
    }
    timeline_path = AUDIO_DIR / "timeline.json"
    timeline_path.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    print(f"Master audio ready ({active_voice}): {master_wav} ({total_duration:.2f}s)")


if __name__ == "__main__":
    asyncio.run(main_async())
