"""Synthesize narration locally with ffmpeg/libflite and mix a complete AAC track."""
from pathlib import Path
import json
import math
import subprocess
import wave

from story import SLIDES

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]
WORK = PROJECT / "scripts/demo-video/work/narration"
SAMPLE_RATE = 48000


def run(command: list[str]):
    subprocess.run(command, check=True)


def synthesize(slide: dict, index: int) -> tuple[Path, float]:
    text_path = WORK / f"{index + 1:02d}-{slide['id']}.txt"
    wav_path = WORK / f"{index + 1:02d}-{slide['id']}.wav"
    text_path.write_text(slide["narration"] + "\n", encoding="utf-8")
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"flite=textfile='{text_path}':voice=slt",
        "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(wav_path),
    ])
    with wave.open(str(wav_path), "rb") as wav:
        seconds = wav.getnframes() / wav.getframerate()
    if seconds > slide["seconds"] - 1.0:
        raise ValueError(f"Narration for {slide['id']} is {seconds:.2f}s, longer than its slide.")
    return wav_path, seconds


def pcm_bytes(wav_path: Path) -> bytes:
    with wave.open(str(wav_path), "rb") as wav:
        return wav.readframes(wav.getnframes())


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    pcm = bytearray()
    timeline = []
    for index, slide in enumerate(SLIDES):
        wav_path, speech_seconds = synthesize(slide, index)
        speech = pcm_bytes(wav_path)
        total_samples = int(slide["seconds"] * SAMPLE_RATE)
        lead = int(0.65 * SAMPLE_RATE)
        available = total_samples - lead
        samples = len(speech) // 2
        if samples > available:
            raise ValueError(f"Speech overruns slide {slide['id']}.")
        tail = available - samples
        # 30 ms raised-cosine fades keep speech and silence clicks-free.
        fade = min(int(0.03 * SAMPLE_RATE), samples // 2)
        buffer = bytearray(speech)
        for n in range(fade):
            gain = 0.5 - 0.5 * math.cos(math.pi * n / max(1, fade - 1))
            for channel in (0, 1):
                offset = 2 * (n if channel == 0 else samples - 1 - n)
                value = int.from_bytes(buffer[offset:offset + 2], "little", signed=True)
                buffer[offset:offset + 2] = int(value * gain).to_bytes(2, "little", signed=True)
        segment = bytearray(total_samples * 2)
        segment[lead * 2:lead * 2 + len(buffer)] = buffer
        pcm.extend(segment)
        timeline.append({
            "id": slide["id"],
            "start_seconds": len(pcm) / 2 / SAMPLE_RATE - slide["seconds"],
            "slide_seconds": slide["seconds"],
            "speech_seconds": round(speech_seconds, 3),
            "lead_seconds": 0.65,
            "trailing_silence_seconds": round(tail / SAMPLE_RATE, 3),
            "voice": "flite/slt",
            "text": str(WORK / f"{index + 1:02d}-{slide['id']}.txt"),
            "wav": str(wav_path),
        })
        print(f"Narration {index + 1:02d}: {slide['id']} {speech_seconds:.2f}s / {slide['seconds']}s")
    mixed = WORK / "complete-track.wav"
    with wave.open(str(mixed), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)
    (WORK / "timeline.json").write_text(json.dumps(timeline, indent=2) + "\n", encoding="utf-8")
    print(f"Audio track: {mixed} ({len(pcm) / 2 / SAMPLE_RATE:.2f}s)")


if __name__ == "__main__":
    main()
