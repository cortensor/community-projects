#!/usr/bin/env python3
"""BukuWarung — a warung (small Indonesian shop) ledger agent on OpenMinion 0.1.

The shopkeeper writes sales the way they already do, in free Indonesian text:

    jual kopi 3, mie goreng 2, utang Budi 5000, bayar Sari 10000

An OpenMinion agent (real model, Groq provider by default) turns that note
into structured entries. Money is never computed by the model: every amount
is priced from a local price book and totalled in plain Python, and any
entry the model invents that is not in the price book is rejected and
reported, never silently booked.

Without --openminion a deterministic parser handles the same note format,
so the ledger works offline and the test-suite needs no key. The agent path
adds tolerance for messy real-world notes ("kopinya tiga ya, mie-nya 2").

Usage:
    python3 bukuwarung.py "jual kopi 3, mie goreng 2, utang Budi 5000"
    python3 bukuwarung.py --openminion "kopinya tiga, mie goreng dua, Budi ngutang lima ribu"
    python3 bukuwarung.py --file examples/hari-ini.txt
    python3 bukuwarung.py --report          # totals from ledger.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- price book
# Unit prices in IDR. Edit freely; unknown items are rejected, not guessed.
PRICE_BOOK: dict[str, int] = {
    "kopi": 3_000,
    "teh": 3_000,
    "mie goreng": 12_000,
    "mie rebus": 12_000,
    "nasi bungkus": 10_000,
    "gorengan": 1_000,
    "kerupuk": 1_000,
    "air mineral": 4_000,
    "es teh": 4_000,
    "rokok": 18_000,
    "gula 1kg": 17_000,
    "beras 1kg": 14_000,
    "telur": 2_500,
    "sabun": 5_000,
    "shampoo sachet": 1_500,
}

LEDGER_PATH = Path("ledger.json")

NUMBER_WORDS = {
    "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
    "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9, "sepuluh": 10,
    "sebelas": 11, "selusin": 12,
}


@dataclass
class Entry:
    kind: str            # "sale" | "debt" | "payment"
    name: str            # item name, or person for debt/payment
    qty: int = 1
    amount: int = 0      # IDR, always computed locally for sales

    def to_dict(self) -> dict:
        return {"kind": self.kind, "name": self.name,
                "qty": self.qty, "amount": self.amount}


@dataclass
class ParseResult:
    entries: list[Entry] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)


def _qty(token: str) -> int | None:
    token = token.strip().lower()
    if token.isdigit():
        return int(token)
    return NUMBER_WORDS.get(token)


def normalize_item(name: str) -> str:
    """Strip Indonesian possessive suffixes models tend to keep: kopinya -> kopi."""
    key = name.strip().lower().strip(".,!?")
    for suffix in ("nya",):
        if key.endswith(suffix) and key[: -len(suffix)] in PRICE_BOOK:
            return key[: -len(suffix)]
    # multi-word: "mie gorengnya" -> "mie goreng"
    words = key.split()
    if words and words[-1].endswith("nya"):
        candidate = " ".join(words[:-1] + [words[-1][:-3]])
        if candidate in PRICE_BOOK:
            return candidate
    return key


def price_sale(name: str, qty: int, result: ParseResult) -> None:
    """Book a sale only if the item is in the price book."""
    key = normalize_item(name)
    if key not in PRICE_BOOK:
        result.rejected.append(f"unknown item: {name!r} (not in price book)")
        return
    if qty <= 0:
        result.rejected.append(f"non-positive qty for {name!r}: {qty}")
        return
    result.entries.append(Entry("sale", key, qty, PRICE_BOOK[key] * qty))


# ------------------------------------------------------- deterministic parser
def parse_note_deterministic(note: str) -> ParseResult:
    """Parse the documented note format without a model.

    Segments are comma/semicolon separated:
        [jual] <item> <qty>      sale
        utang <name> <amount>    new debt (amount in IDR)
        bayar <name> <amount>    debt repayment
    """
    result = ParseResult()
    for raw in re.split(r"[,;]", note):
        seg = raw.strip().lower()
        if not seg:
            continue
        seg = re.sub(r"^(jual|terjual)\s+", "", seg)
        m = re.match(r"^(utang|ngutang)\s+(\S+)\s+(\d+)$", seg)
        if m:
            result.entries.append(Entry("debt", m.group(2).title(), 1, int(m.group(3))))
            continue
        m = re.match(r"^bayar\s+(\S+)\s+(\d+)$", seg)
        if m:
            result.entries.append(Entry("payment", m.group(1).title(), 1, int(m.group(2))))
            continue
        m = re.match(r"^(.+?)\s+(\S+)$", seg)
        if m and _qty(m.group(2)) is not None:
            price_sale(m.group(1), _qty(m.group(2)), result)
            continue
        result.rejected.append(f"could not parse segment: {raw.strip()!r}")
    return result


# ------------------------------------------------------------ OpenMinion path
AGENT_INSTRUCTIONS = (
    "You parse free-text Indonesian warung (small shop) sales notes into JSON. "
    "Reply with ONLY a JSON object, no prose, no markdown fences, shaped like: "
    '{"entries":[{"kind":"sale","name":"kopi","qty":3},'
    '{"kind":"debt","name":"Budi","amount":5000},'
    '{"kind":"payment","name":"Sari","amount":10000}]}. '
    "kind is sale, debt or payment. For sales give the item name exactly as "
    "written (lowercase) and qty as an integer; never compute prices or totals. "
    "For debt/payment give the person's name and amount in IDR as an integer "
    "(lima ribu = 5000). If a segment is unclear, omit it."
)


def extract_json(text: str) -> dict | None:
    """Pull the first JSON object out of a model reply.

    OpenMinion replies may arrive wrapped (e.g. respond(answer="...")) or
    with prose around the JSON, so scan for balanced braces instead of
    trusting the whole reply to be JSON.
    """
    start = text.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    return None


def entries_from_model_json(payload: dict) -> ParseResult:
    """Validate model output; price sales locally, reject inventions."""
    result = ParseResult()
    for raw in payload.get("entries", []):
        kind = str(raw.get("kind", "")).lower()
        name = str(raw.get("name", "")).strip()
        if kind == "sale":
            qty = raw.get("qty")
            if not isinstance(qty, int):
                result.rejected.append(f"sale without integer qty: {raw!r}")
                continue
            price_sale(name, qty, result)
        elif kind in ("debt", "payment"):
            amount = raw.get("amount")
            if not name or not isinstance(amount, int) or amount <= 0:
                result.rejected.append(f"bad {kind} entry: {raw!r}")
                continue
            result.entries.append(Entry(kind, name.title(), 1, amount))
        else:
            result.rejected.append(f"unknown kind: {raw!r}")
    return result


def parse_note_openminion(note: str, config_path: str) -> tuple[ParseResult, dict]:
    """Run one OpenMinion agent turn; return (result, run stats)."""
    from openminion.api.agent import Agent  # imported lazily: offline mode needs no SDK

    agent = Agent(
        instructions=AGENT_INSTRUCTIONS,
        config_path=config_path,
        tools=[],
        name="bukuwarung",
    )
    try:
        run = agent.run(note)
    finally:
        agent.close()
    payload = extract_json(run.text)
    if payload is None:
        result = ParseResult(rejected=[f"model reply contained no JSON: {run.text[:200]!r}"])
    else:
        result = entries_from_model_json(payload)
    return result, dict(run.stats or {})


# ------------------------------------------------------------------- ledger
def load_ledger(path: Path = LEDGER_PATH) -> list[dict]:
    if path.exists():
        return json.loads(path.read_text())
    return []


def save_entries(entries: list[Entry], path: Path = LEDGER_PATH) -> list[dict]:
    ledger = load_ledger(path)
    ledger.extend(e.to_dict() for e in entries)
    path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False))
    return ledger


def report(ledger: list[dict]) -> str:
    sales = sum(e["amount"] for e in ledger if e["kind"] == "sale")
    debts: dict[str, int] = {}
    for e in ledger:
        if e["kind"] == "debt":
            debts[e["name"]] = debts.get(e["name"], 0) + e["amount"]
        elif e["kind"] == "payment":
            debts[e["name"]] = debts.get(e["name"], 0) - e["amount"]
    lines = [f"Total penjualan : Rp{sales:,}".replace(",", ".")]
    owing = {n: a for n, a in sorted(debts.items()) if a != 0}
    if owing:
        lines.append("Utang pelanggan :")
        for name, amount in owing.items():
            lines.append(f"  {name:<12} Rp{amount:,}".replace(",", "."))
    else:
        lines.append("Utang pelanggan : tidak ada")
    return "\n".join(lines)


def format_result(result: ParseResult) -> str:
    lines = []
    for e in result.entries:
        if e.kind == "sale":
            lines.append(f"  jual  {e.name:<14} x{e.qty:<3} Rp{e.amount:,}".replace(",", "."))
        elif e.kind == "debt":
            lines.append(f"  utang {e.name:<14}      Rp{e.amount:,}".replace(",", "."))
        else:
            lines.append(f"  bayar {e.name:<14}      Rp{e.amount:,}".replace(",", "."))
    for r in result.rejected:
        lines.append(f"  DITOLAK: {r}")
    return "\n".join(lines) if lines else "  (tidak ada entri)"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("note", nargs="?", help="sales note, e.g. 'jual kopi 3, utang Budi 5000'")
    ap.add_argument("--openminion", action="store_true",
                    help="parse with an OpenMinion agent (real model) instead of the offline parser")
    ap.add_argument("--config", default=".openminion/agents.json",
                    help="OpenMinion config path (default: .openminion/agents.json)")
    ap.add_argument("--file", help="read notes from a file, one note per line")
    ap.add_argument("--report", action="store_true", help="print totals from ledger.json and exit")
    ap.add_argument("--no-save", action="store_true", help="do not append to ledger.json")
    args = ap.parse_args(argv)

    if args.report:
        print(report(load_ledger()))
        return 0

    notes = []
    if args.file:
        notes = [ln.strip() for ln in Path(args.file).read_text().splitlines() if ln.strip()]
    elif args.note:
        notes = [args.note]
    else:
        ap.error("give a note, --file, or --report")

    for note in notes:
        print(f"Catatan: {note}")
        if args.openminion:
            result, stats = parse_note_openminion(note, args.config)
            print(f"  [openminion] llm_calls={stats.get('llm_calls')} "
                  f"input_tokens={stats.get('input_tokens')} "
                  f"output_tokens={stats.get('output_tokens')} "
                  f"duration_ms={stats.get('duration_ms')}")
        else:
            result = parse_note_deterministic(note)
        print(format_result(result))
        if result.entries and not args.no_save:
            save_entries(result.entries)
    if not args.no_save:
        print("\n== Laporan ==")
        print(report(load_ledger()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
