"""Encode the offline ClaimLedger film with deterministic 0.65 second transitions."""
from pathlib import Path
import argparse
import json
import subprocess

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]
FPS = 24
W, H = 1920, 1080
FADE = 0.65


def run(command: list[str], log_path: Path | None = None):
    if log_path:
        with log_path.open("w", encoding="utf-8") as log:
            subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
    else:
        subprocess.run(command, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--crf", type=int, default=20)
    parser.add_argument("--preset", default="veryfast")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    manifest = json.loads((ROOT / "work/slides/manifest.json").read_text(encoding="utf-8"))
    slides = manifest["slides"]
    inputs = []
    for row in slides:
        inputs.extend(["-loop", "1", "-framerate", str(FPS), "-t", str(row["hold_seconds"]), "-i", str(ROOT / "work/slides" / row["image"])])
    audio = ROOT / "work/narration/complete-track.wav"
    inputs.extend(["-i", str(audio)])
    filters = []
    for index, row in enumerate(slides):
        filters.append(
            f"[{index}:v]scale={W}:{H},setsar=1,fps={FPS},format=yuv420p,"
            f"trim=duration={row['hold_seconds']},setpts=PTS-STARTPTS[v{index}]"
        )
    previous = "v0"
    offset = float(slides[0]["hold_seconds"]) - FADE
    for index in range(1, len(slides)):
        output = f"x{index}"
        filters.append(
            f"[{previous}][v{index}]xfade=transition=fade:duration={FADE}:offset={offset:.3f}[{output}]"
        )
        previous = output
        if index + 1 < len(slides):
            offset += float(slides[index]["hold_seconds"]) - FADE
    duration = sum(float(row["hold_seconds"]) for row in slides)
    filters.append(f"[{previous}]fade=t=out:st={duration - 1.5:.3f}:d=1.5,format=yuv420p[vout]")
    output = PROJECT / "artifacts/claimledger-demo.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    filter_path = ROOT / "work/encode-filter.txt"
    filter_path.write_text(";\n".join(filters) + "\n", encoding="utf-8")
    command = [
        "ffmpeg", "-hide_banner", "-y", *inputs,
        "-filter_complex_script", str(filter_path),
        "-map", "[vout]", "-map", f"{len(slides)}:a:0",
        "-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
        "-threads", str(args.threads), "-pix_fmt", "yuv420p", "-t", str(duration),
        "-r", str(FPS), "-g", str(FPS * 2),
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "1",
        "-movflags", "+faststart", "-shortest",
        "-metadata", "title=ClaimLedger - Local-first adversarial claim verification",
        "-metadata", "comment=Offline English demo; no credentials or live model calls.",
        str(output),
    ]
    log_path = ROOT / "work/encode.log"
    run(command, log_path)
    print(json.dumps({"output": str(output), "bytes": output.stat().st_size}, indent=2))


if __name__ == "__main__":
    main()
