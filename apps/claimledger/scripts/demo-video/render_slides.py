"""Render 1920x1080 ClaimLedger slides with Pillow; encode_video adds transitions."""
from pathlib import Path
import hashlib
import json

from drawing import (
    CARD,
    DIM,
    FADE,
    FONTS,
    FPS,
    H,
    MUTED,
    PALETTES,
    TEXT,
    W,
    base,
    bullet_list,
    draw_wrapped,
    font,
    rounded,
    wrap,
)
from slides import (
    architecture_slide,
    closing_slide,
    commands_slide,
    evidence_slide,
    review_slide,
    standard_slide,
    title_slide,
)
from story import SLIDES

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]


def render_slide(slide, row=None, demo=None):
    if slide["id"] == "title":
        return title_slide(slide)
    if slide["id"] == "architecture":
        return architecture_slide(slide)
    if slide["id"] == "commands":
        return commands_slide(slide, demo)
    if slide["id"] in ("numeric", "symptom"):
        return evidence_slide(slide, row)
    if slide["id"] == "review":
        return review_slide(slide, row)
    if slide["id"] == "closing":
        return closing_slide(slide)
    return standard_slide(slide)


def write_manifest(slides_dir, timeline, rows, demo):
    payload = {
        "width": W, "height": H, "fps": FPS, "fade_seconds": FADE,
        "slides": timeline, "verified_results": rows,
        "offline_demo": {
            "evidence_mode": demo["evidence_mode"], "model_run": demo["model_run"],
            "results": [{"claim": x["claim"], "status": x["status"], "confidence": x["confidence"]} for x in demo["results"]],
            "persisted_audit": demo["persisted_audit"],
        },
    }
    (slides_dir / "manifest.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def run(project: Path, rows: dict, demo: dict):
    slides_dir = project / "scripts/demo-video/work/slides"
    slides_dir.mkdir(parents=True, exist_ok=True)
    timeline = []
    for index, slide in enumerate(SLIDES):
        image = render_slide(slide, rows.get(slide["id"]), demo)
        path = slides_dir / f"{index + 1:02d}-{slide['id']}.png"
        image.save(path, optimize=True)
        timeline.append({
            "index": index + 1, "id": slide["id"], "image": path.name,
            "hold_seconds": slide["seconds"], "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })
    write_manifest(slides_dir, timeline, rows, demo)
    return slides_dir, timeline


if __name__ == "__main__":
    from story import assert_verified_results, load_demo_summary, load_verified

    verified = load_verified(PROJECT)
    assert_verified_results(verified)
    folder, info = run(PROJECT, verified, load_demo_summary(PROJECT))
    print(json.dumps({"slides": str(folder), "count": len(info)}, indent=2))
