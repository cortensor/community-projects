"""Render one `script` recording into a silent 1920x1080 MP4 clip, no caption bar.

    python3 render_clip.py typescript.txt timing.txt out.mp4 [--cap-delay 1.5] [--max-seconds 120]

Reuses the terminal emulator in ../../scripts/render_video.py, at 1080p with a larger font.
Long waits (model calls) are cut to --cap-delay seconds each so the clip stays short.
"""
import argparse, os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts"))
import render_video as rv  # noqa: E402

rv.W, rv.H, rv.FPS = 1920, 1080, 30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("typescript"); ap.add_argument("timing"); ap.add_argument("out")
    ap.add_argument("--cap-delay", type=float, default=1.5)
    ap.add_argument("--max-seconds", type=float, default=120)
    ap.add_argument("--still", help="also save the last frame as this PNG")
    a = ap.parse_args()
    events = rv.read_events(a.typescript, a.timing)
    delays = [min(d, a.cap_delay) for d, _ in events]
    scale = min(1.0, a.max_seconds / (sum(delays) + 3))
    font, cap = rv.load_font(26), rv.load_font(30)
    cw, lh = int(round(font.getlength("M"))), 34
    term = rv.Term((rv.W - 32) // cw)
    rows = (rv.H - 20) // lh
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{rv.W}x{rv.H}", "-r", str(rv.FPS), "-i", "-", "-c:v", "libx264",
                           "-pix_fmt", "yuv420p", "-crf", "20", a.out], stdin=subprocess.PIPE)
    t = ft = 0.0; n = 0
    cur = rv.render(term, font, rows, cw, lh, cap)
    for (_, chunk), dl in zip(events, delays):
        t += dl * scale
        while ft < t:
            ff.stdin.write(cur); ft += 1 / rv.FPS; n += 1
        term.feed(chunk)
        cur = rv.render(term, font, rows, cw, lh, cap)
    for _ in range(rv.FPS * 3):
        ff.stdin.write(cur); n += 1
    ff.stdin.close(); ff.wait()
    if a.still:
        from PIL import Image
        Image.frombytes("RGB", (rv.W, rv.H), cur).save(a.still)
    print(f"{a.out}: {n / rv.FPS:.1f} s")


if __name__ == "__main__":
    main()
