"""Narration -> public/audio/<scene>.mp3 + public/timing.json (word timings for subtitles)."""

import asyncio
import json
import sys
from pathlib import Path

import edge_tts

VOICE = sys.argv[1] if len(sys.argv) > 1 else "en-US-AndrewMultilingualNeural"
OUT = Path("public")


async def scene(s: dict) -> dict:
    words = []
    comm = edge_tts.Communicate(s["text"], VOICE, rate="+4%", boundary="WordBoundary")
    with open(OUT / "audio" / f"{s['id']}.mp3", "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"text": chunk["text"], "start": chunk["offset"] / 1e7,
                              "end": (chunk["offset"] + chunk["duration"]) / 1e7})
    tokens = s["text"].split()  # same count as word boundaries: keep the punctuation for subtitles
    if len(tokens) == len(words):
        for w, tok in zip(words, tokens):
            w["shown"] = tok
    return {"id": s["id"], "words": words, "duration": words[-1]["end"] if words else 0}


async def main() -> None:
    (OUT / "audio").mkdir(parents=True, exist_ok=True)
    scenes = json.loads(Path("narration.json").read_text(encoding="utf-8"))
    timing = [await scene(s) for s in scenes]
    (OUT / "timing.json").write_text(json.dumps(timing, indent=1), encoding="utf-8")
    for t in timing:
        print(f"{t['id']:8} {t['duration']:6.1f}s {len(t['words'])} words")
    print(f"total {sum(t['duration'] for t in timing):.1f}s")


asyncio.run(main())
