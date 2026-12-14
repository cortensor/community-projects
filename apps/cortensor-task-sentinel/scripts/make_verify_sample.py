"""Write the sample receipts for docs/verify.html and embed them in the page.

Three demo validators run `sentinel batch` on examples/tasks.jsonl. A fourth key, which is not
in the trusted list, signs a receipt that certifies the exploit. Every private key lives in a
temporary folder that is deleted when this script ends, so nobody can sign more demo receipts.

    uv run python scripts/make_verify_sample.py
"""

import json
import os
import re
import tempfile
from pathlib import Path

from cortensor_validator.receipts import (
    generate_key,
    load_private_key,
    run_batch,
    sign_receipt,
)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "examples" / "receipts"
PAGE = ROOT / "docs" / "verify.html"
VALIDATORS = ("val-a", "val-b", "val-c")
MINIMUM = 3
SAMPLE_BLOCK = re.compile(
    r'(<script type="application/json" id="sample">)(.*?)(</script>)', re.DOTALL
)


def batch(name: str, keys: Path) -> tuple[list[dict], Path, str]:
    key = keys / f"{name}.key"
    pub = generate_key(key)
    os.environ["CORTENSOR_VALIDATOR_ID"] = name
    out = keys / f"{name}.jsonl"
    if run_batch(ROOT / "examples" / "tasks.jsonl", out, key) != 0:
        raise SystemExit(f"sentinel batch failed for {name}")
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    return rows, key, pub


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}
    trusted = [
        "# Demo validator keys for docs/verify.html. Their private keys were deleted after signing."
    ]
    with tempfile.TemporaryDirectory() as keys:
        for name in VALIDATORS:
            rows, _, pub = batch(name, Path(keys))
            files[f"{name}.jsonl"] = "".join(json.dumps(r) + "\n" for r in rows)
            trusted.append(f"{pub}  # {name}")
        rows, key, _ = batch("untrusted", Path(keys))
        private = load_private_key(key)
        for row in rows:
            if row["task_id"] == "task-exploit-os":
                row["outcome"] = "CERTIFIED"
                row["signature"] = sign_receipt(row, private)
        files["untrusted.jsonl"] = "".join(json.dumps(r) + "\n" for r in rows)
    trusted_text = "\n".join(trusted) + "\n"
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8")
    (OUT / "trusted.txt").write_text(trusted_text, encoding="utf-8")
    sample = json.dumps(
        {"files": files, "trusted": trusted_text, "minimum": MINIMUM}, indent=1
    )
    page = PAGE.read_text(encoding="utf-8")
    page, count = SAMPLE_BLOCK.subn(
        lambda m: m.group(1) + "\n" + sample.replace("</", "<\\/") + "\n" + m.group(3),
        page,
    )
    if count != 1:
        raise SystemExit("docs/verify.html has no sample block")
    PAGE.write_text(page, encoding="utf-8")
    print(
        f"wrote {len(files)} receipt files and trusted.txt to {OUT}, embedded them in {PAGE}"
    )


if __name__ == "__main__":
    main()
