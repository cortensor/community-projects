# The demo video, as code

The video is generated, not edited. [Remotion](https://www.remotion.dev) renders the scenes in `src/Video.tsx`. The narration comes from `narration.json` through a neural voice (`edge-tts`, voice `en-US-AndrewNeural`). Each scene's visuals and the word-by-word subtitles are timed to the narrator's word boundaries. Every number on screen is the same number the README and `JUDGES.md` give, and the terminal scene is the real output of `andal demo` (`public/demo.txt`).

```bash
uv venv .venv-tts && uv pip install --python .venv-tts edge-tts
.venv-tts/Scripts/python tts.py en-US-AndrewNeural   # writes public/audio/*.mp3 and public/timing.json
npm install
npx remotion render src/index.ts Andal out/andal-demo.mp4
```
