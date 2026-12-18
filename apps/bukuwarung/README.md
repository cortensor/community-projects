# BukuWarung — warung ledger agent on OpenMinion 0.1

Cortensor Hackathon #5 entry. A small, working agent for Indonesian *warung*
(small neighbourhood shops): the shopkeeper writes sales the way they already
do — free text, messy, in Indonesian — and BukuWarung turns it into a priced
ledger with customer-debt tracking.

```
$ python3 bukuwarung.py --openminion "kopinya tiga ya, mie gorengnya dua, Budi ngutang lima ribu, gorengan sepuluh"
Catatan: kopinya tiga ya, mie gorengnya dua, Budi ngutang lima ribu, gorengan sepuluh
  [openminion] llm_calls=1 input_tokens=1949 output_tokens=377 duration_ms=19373
  jual  kopi           x3   Rp9.000
  jual  mie goreng     x2   Rp24.000
  utang Budi                Rp5.000
  jual  gorengan       x10  Rp10.000

== Laporan ==
Total penjualan : Rp43.000
Utang pelanggan :
  Budi         Rp5.000
```

## Design rule: the model never touches money

The OpenMinion agent only *parses*: it returns structured entries
(`sale` / `debt` / `payment`, item name, quantity). Every price comes from a
local price book in `bukuwarung.py`, every total is computed in plain Python,
and anything the model invents that is not in the price book is **rejected
and printed**, never silently booked. A hallucination can lose an entry; it
cannot corrupt the books.

## Run it

Offline (no key, deterministic parser for the documented note format):

```bash
python3 bukuwarung.py "jual kopi 3, mie goreng 2, utang Budi 5000"
python3 bukuwarung.py --file examples/hari-ini.txt
python3 bukuwarung.py --report
python3 -m unittest -v        # 12 tests, no network
```

With a real model through the OpenMinion 0.1 Python SDK:

```bash
pip install "openminion==0.1.27"
openminion config init --provider groq     # or openai / anthropic / ollama / ...
export GROQ_API_KEY=...                    # your own free-tier key
python3 bukuwarung.py --openminion "kopinya tiga, Budi ngutang lima ribu"
```

Note format (offline parser): comma-separated segments —
`[jual] <item> <qty>`, `utang <name> <amount>`, `bayar <name> <amount>`.
Quantities may be Indonesian number words (`tiga`, `sepuluh`). The agent path
accepts messier notes (suffixes like `kopinya`, filler words, `ngutang`).

Entries append to `ledger.json` in the working directory; `--report` prints
sales total and outstanding customer debt. Edit `PRICE_BOOK` in
`bukuwarung.py` for your own shop.

## Demo

`docs/demo/bukuwarung-demo.mp4` (80s) shows real terminal output: the
offline parser, a live OpenMinion agent run against Groq
(`openai/gpt-oss-120b`, free tier), and the test suite. No mockup — the
frames are rendered from captured stdout of the commands shown.

## Docs

- `docs/SDK_WORKFLOW.md` — how the OpenMinion SDK is used
- `BUILDING_BLOCKS_TESTED.md` — what was exercised, what worked, what broke
- `WHAT_WE_LEARNED.md` — actionable feedback for the OpenMinion team

## Honest scope

Verified live 2026-12-19 with `openminion==0.1.27` and the Groq provider
(free tier, `openai/gpt-oss-120b`). No Cortensor Portal access was available
in the build environment, so no Portal/Gemma4 results are claimed. Sample
notes are synthetic. AI-assisted development was used, as the hackathon
rules explicitly allow.

MIT licensed.
