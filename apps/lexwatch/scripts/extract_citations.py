"""Read Acervo guide files (read-only) and write every planalto.gov.br citation to data/citations.json."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

FIELD = re.compile(r"""^\s*(id|titulo|descricao|fonte|url|consultadoEm)\s*:\s*(["'])(.*)\2\s*,?\s*$""")


def parse_guide(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    guide_id = guide_title = ""
    rows, cur = [], {}
    for line in lines:
        m = FIELD.match(line)
        if not m:
            continue
        key, val = m.group(1), m.group(3).replace("\\'", "'").replace('\\"', '"')
        if not guide_id and key == "id":
            guide_id = val
            continue
        if not guide_title and key == "titulo":
            guide_title = val
            continue
        if key == "id":
            cur = {"step_id": val}
        cur[key] = val
        if key == "consultadoEm" and "planalto.gov.br" in cur.get("url", ""):
            rows.append({"guide_id": guide_id, "guide_title": guide_title, "guide_file": path.name, **cur})
            cur = {}
    return rows


def main(src: str, dst: str) -> None:
    rows = []
    for path in sorted(Path(src).glob("*.ts")):
        if path.name.startswith("index"):
            continue
        rows.extend(parse_guide(path))
    Path(dst).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} citations, {len({r['url'] for r in rows})} laws, {len({r['guide_id'] for r in rows})} guides")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
