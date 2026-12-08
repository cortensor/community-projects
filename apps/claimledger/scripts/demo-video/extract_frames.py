"""Extract inspection frames from the real MP4 and record text/visual checks."""
from pathlib import Path
import json
import subprocess

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]
VIDEO = PROJECT / "artifacts/claimledger-demo.mp4"
FRAMES = PROJECT / "artifacts/demo-frames"
FRAME_SPECS = [
    ("01-title", 5.0, ["ClaimLedger", "Local-first adversarial claim verification"]),
    ("02-problem", 16.0, ["Fluent text is not evidence", "240", "180"]),
    ("03-architecture", 34.0, ["Agent.run", "Deterministic Python", "persist_audit"]),
    ("04-commands", 55.0, ["python -m claim_ledger demo", "--approve", "python -m pytest -q"]),
    ("05-approval", 72.0, ["Without", "approval", "audit.json"]),
    ("06-numeric", 91.0, ["CONTRADICTED", "O 7", "numeric_mismatch", "SRC1:S001"]),
    ("07-symptom", 108.0, ["SUPPORTED", "1 O", "SRC1:S002"]),
    ("08-review", 127.0, ["negation_mismatch", "contradicted", "0.7", "SRC2:S001"]),
    ("09-limits", 145.0, ["not semantic entailment", "local text snapshots", "Human review"]),
    ("10-closing", 164.0, ["Make every claim inspectable", "approval_callback", "ClaimLedger"]),
]


def main():
    FRAMES.mkdir(parents=True, exist_ok=True)
    results = []
    for name, seconds, expected in FRAME_SPECS:
        output = FRAMES / f"{name}.png"
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(seconds), "-i", str(VIDEO), "-frames:v", "1", str(output),
        ], check=True)
        if not output.exists() or output.stat().st_size == 0:
            raise ValueError(f"Frame extraction failed: {output}")
        ocr = subprocess.run(["tesseract", str(output), "stdout"], check=True, capture_output=True, text=True).stdout
        normalized = " ".join(ocr.split()).lower()
        missing = [item for item in expected if item.lower() not in normalized]
        results.append({
            "frame": output.name,
            "seconds": seconds,
            "bytes": output.stat().st_size,
            "expected_text": expected,
            "missing_expected_text": missing,
            "ocr_text": ocr,
        })
        print(f"{name}: {output.stat().st_size} bytes; missing={missing}")
    report = {"video": str(VIDEO), "frames": results}
    (ROOT / "work/frame-inspection.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    failures = sum(bool(row["missing_expected_text"]) for row in results)
    if failures:
        raise ValueError(f"OCR inspection found missing expected text in {failures} frames.")


if __name__ == "__main__":
    main()
