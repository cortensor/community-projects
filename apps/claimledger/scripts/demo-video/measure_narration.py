"""Measure every narration segment before committing to the final slide timing."""
from pathlib import Path
import json
import subprocess
import wave

from story import SLIDES

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work/narration"
SAMPLE_RATE = 48000


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    measurements = []
    for index, slide in enumerate(SLIDES):
        text_path = WORK / f"{index + 1:02d}-{slide['id']}.txt"
        wav_path = WORK / f"{index + 1:02d}-{slide['id']}.wav"
        text_path.write_text(slide["narration"] + "\n", encoding="utf-8")
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"flite=textfile='{text_path}':voice=slt",
            "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(wav_path),
        ], check=True)
        with wave.open(str(wav_path), "rb") as wav:
            seconds = wav.getnframes() / wav.getframerate()
        measurements.append({"id": slide["id"], "speech_seconds": round(seconds, 3), "slide_seconds": slide["seconds"]})
        print(f"{index + 1:02d} {slide['id']}: speech={seconds:.2f}s slide={slide['seconds']}s")
    (WORK / "measurements.json").write_text(json.dumps(measurements, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
