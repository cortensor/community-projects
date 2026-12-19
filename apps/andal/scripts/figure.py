"""docs/summary.svg: raw vs andal, with 95% Wilson intervals, read from the committed evidence/*/summary.json.

    python scripts/figure.py
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# (evidence dir, summary key prefix, metric, row label, note)
ROWS = [
    ("portal-oss-20b-t900", "portal/oss-20b", "delivered", "Cortensor Portal oss-20b", "upstream calls delivered as HTTP 200"),
    ("portal-gemma4", "portal/gemma4", "delivered", "Cortensor Portal gemma4", "upstream calls delivered as HTTP 200"),
    ("claude-haiku-control-n3", "claude-haiku", "pass", "Claude Haiku 5.5 (control arm)", "tasks passed, 3 runs per task"),
    ("openrouter-gpt-oss-20b-n3", "gpt-oss-20b", "pass", "OpenRouter gpt-oss-20b", "tasks passed; stopped by provider 402s"),
]
RAW, ANDAL = "#f47230", "#257de0"  # categorical slots 2 and 1 of the validated default palette (light surface)
INK, INK2, GRID = "#1f1f1f", "#5f5f5f", "#e4e4e4"
W, LEFT, RIGHT, TOP, ROW_H = 1000, 330, 60, 86, 92


def x(rate: float) -> float:
    return LEFT + rate * (W - LEFT - RIGHT)


def main() -> None:
    h = TOP + ROW_H * len(ROWS) + 46
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" font-family="Segoe UI, Helvetica, Arial, sans-serif">',
         f'<rect width="{W}" height="{h}" rx="12" fill="#ffffff"/>',
         f'<text x="24" y="36" font-size="20" font-weight="600" fill="{INK}">Without Andal vs with Andal, same agent traffic</text>',
         f'<circle cx="{LEFT}" cy="62" r="6" fill="{RAW}"/><text x="{LEFT + 12}" y="67" font-size="15" fill="{INK}">raw</text>',
         f'<circle cx="{LEFT + 70}" cy="62" r="6" fill="{ANDAL}"/><text x="{LEFT + 82}" y="67" font-size="15" fill="{INK}">with Andal</text>',
         f'<text x="{W - RIGHT}" y="67" font-size="13" text-anchor="end" fill="{INK2}">bars: 95% Wilson interval</text>']
    for p in (0, .25, .5, .75, 1):
        o.append(f'<line x1="{x(p):.0f}" y1="{TOP}" x2="{x(p):.0f}" y2="{h - 40}" stroke="{GRID}"/>')
        o.append(f'<text x="{x(p):.0f}" y="{h - 18}" font-size="13" text-anchor="middle" fill="{INK2}">{p:.0%}</text>')
    for i, (d, key, metric, label, note) in enumerate(ROWS):
        s = json.loads((ROOT / "evidence" / d / "summary.json").read_text(encoding="utf-8"))
        y0 = TOP + i * ROW_H + 26
        o.append(f'<text x="24" y="{y0 + 4}" font-size="16" font-weight="600" fill="{INK}">{label}</text>')
        o.append(f'<text x="24" y="{y0 + 26}" font-size="13" fill="{INK2}">{note}</text>')
        for j, (arm, color) in enumerate((("raw", RAW), ("andal", ANDAL))):
            r = s[f"{key}|{arm}"]
            k, n = (r["delivered_200"], r["llm_calls"]) if metric == "delivered" else (r["passed"], r["runs"])
            lo, hi = r["delivered_ci95" if metric == "delivered" else "pass_ci95"]
            y = y0 - 6 + j * 26
            o.append(f'<line x1="{x(lo):.1f}" y1="{y}" x2="{x(hi):.1f}" y2="{y}" stroke="{color}" stroke-width="2" stroke-linecap="round"/>')
            o.append(f'<circle cx="{x(k / n):.1f}" cy="{y}" r="6" fill="{color}" stroke="#ffffff" stroke-width="2"/>')
            o.append(f'<text x="{x(hi) + 8:.1f}" y="{y + 5}" font-size="13" fill="{INK}">{k}/{n}</text>')
    o.append("</svg>")
    out = ROOT / "docs" / "summary.svg"
    out.write_text("\n".join(o) + "\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
