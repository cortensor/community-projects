# Demo

- [2b-sieve-demo.mp4](2b-sieve-demo.mp4) — 2:21, 1920×1080, H.264/AAC, narration and 56 px captions. The narration is macOS synthetic speech (Ava).
- [2b-sieve-demo-720p.mp4](2b-sieve-demo-720p.mp4) — the 3.3 MB 1280×720 copy for upload forms with a small cap.
- [2b-sieve-poster.png](2b-sieve-poster.png) — the opening frame.
- [evidence/](evidence/) — the recorded OpenMinion run, proposals, approval bundle, chase list and CLI output.

The video is a recorded CLI and report walkthrough. The run behind it is the real
openminion 0.1.27 run in `evidence/run.json`; the 40-invoice fixture is
synthetic. The terminal scene replays the actual CLI output, and the report
scenes use screenshots of the generated [index.html](../index.html).

The video uses the run's `--approval allow` mode. The report states that no
human was prompted; the default interactive mode is `--approval prompt`.

The generator is [scripts/make_video.py](../scripts/make_video.py). It uses
macOS `say`, ffmpeg and Pillow; the committed report screenshots in `assets/`
came from a real render of the report.
