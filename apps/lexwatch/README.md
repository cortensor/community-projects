# lexwatch

An [OpenMinion](https://github.com/openminion/openminion) agent that checks plain-language legal guides against the official text of Brazilian federal law. It asks a human before it files anything.

Built for Cortensor Hackathon #5 on `openminion==0.1.27`.

> **This folder is the hackathon copy.** The standalone repository, with the 103 saved law pages that `python -m lexwatch check` reads, is https://github.com/lavinialencar/lexwatch. Here `data/` holds only `citations.json`, so `pytest` runs as is; for `check`, clone the standalone repo or run `python scripts/fetch_all.py` first.

**Demo video (1:56):**

https://github.com/user-attachments/assets/823c5a42-0550-4ee0-a944-ef1dc2a31eda

## The problem

[Acervo](https://acervodocs.com) publishes 46 free guides in Portuguese about everyday rights: unemployment insurance, MEI, voter registration, paternity leave. Every step of a guide cites a law and the date someone last checked it. Laws keep changing after a guide ships.

Constitutional Amendment 142 was published on 3 Dec 2026 and added a sixth case to art. 15 of the Constitution, which lists when a citizen loses or has political rights suspended. The voter-registration guide was checked on 29 Nov and still listed five cases. lexwatch caught it on 17 Dec.

## What one real pass found (17 Dec 2026)

| Measure | Count |
|---|---|
| Citations to federal law in the guides | **561** from 46 guides |
| Official pages on planalto.gov.br | 105 URLs, 103 distinct page files |
| Article checks (deterministic, no model) | 682 |
| Flags sent to the agent | 20, covering 19 guide steps |

The agent's verdicts on those 19 steps, each checked by hand afterwards:

| Verdict | Steps | Example |
|---|---|---|
| `outdated` | 1 | voter registration, CF art. 15: EC 142/2026 added inciso III-A |
| `upcoming` | 1 | MEI revenue limit: LC 238/2026 raises it to R$ 140,000, but only from 1 Jan 2028 |
| `check` | 2 | CLT arts. 433 and 392-D: the guide links the amending act, not the CLT, so the article is not on that page |
| `still_correct` | 15 | the amendments touched other incisos or paragraphs |

Raw output: [`out/final_verdicts.json`](out/final_verdicts.json). The run-by-run log with every mistake the agent made and the guard that fixed it is in [`out/RUN1_NOTES.md`](out/RUN1_NOTES.md).

## How it works

```
data/citations.json         561 citations parsed from the guides (scripts/extract_citations.py)
        |
lexwatch/check.py           deterministic, no model
  - planalto pages saved in data/snapshots/, decoded as windows-1252 (see "SDK findings")
  - each cited article parsed from the current compiled text, struck-out wording dropped
  - flag when the article was amended in or after the year the guide was checked,
    was revoked, changed since the baseline, or is missing from the page
        |  20 flags
lexwatch/agent.py           one OpenMinion Agent, a fresh session per flag
  @tool amendment_context   READ_ONLY   guide sentence, the cited lines in force today, recent amendment notes
  @tool amending_act        READ_ONLY   the amending act's date and its own "entra em vigor / produz efeitos" clause
  @tool queue_review        WRITE_SAFE  one verdict + a 2-sentence reason in Portuguese
        |  approval_callback: the human sees the verdict and answers y / sim
out/review_queue.jsonl      what the guide editor reads
```

The model only does the part that needs judgment: read the article in force next to the guide's sentence and decide. Fetching, parsing and diffing stay in plain Python, so they are cheap and testable.

Guards in `queue_review`, each added after a real run went wrong:

1. A verdict other than `check` is refused when the cited article was not found on the official page.
2. A `step_id` that is not in the citation list is refused (the model once queued an id with a typo).
3. A verdict is refused unless `amendment_context` ran for that step in the same session.

And in the runner (`lexwatch/__main__.py`):

1. A run that ends in OpenMinion's canned "could not safely update the task conditions" before any tool call is retried in a fresh session, up to `--retries` times.
2. A rate-limit error (`ProviderError: RATE_LIMITED`) is never retried.

## Setup

Python 3.12. Everything below the first block runs offline and needs no key.

```bash
git clone https://github.com/lavinialencar/lexwatch
cd lexwatch
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                      # 8 tests
python -m lexwatch check    # 682 checks against the saved snapshots
```

Expected output of `check`:

```
{"ok": 662, "amended_recently": 16, "not_found": 3, "no_article_in_fonte": 1}
```

To run the agent you need a model. We used Gemini's free tier through OpenMinion's `gemini` provider (OpenAI-compatible endpoint):

```bash
cp .env.example env.sh       # put your key in env.sh; it is git-ignored
source env.sh
openminion setup --provider gemini --model gemini-3.5-flash-lite --no-chat
python -m lexwatch review --only titulo-eleitor
```

`review` prints each proposed verdict and waits for `y` or `sim`. Add `--yes` to approve without asking. On the voter-registration guide it proposes (from `out/review_full.log`):

```
[approval] queue_review titulo-eleitor/titulo-suspenso-e-direitos-politicos -> outdated: O guia menciona 5 casos
de perda ou suspensão de direitos políticos, mas a Emenda Constitucional nº 142, de 2026, incluiu o inciso III-A
no art. 15 da Constituição Federal [...] tornando o texto do guia desatualizado.
```

To refresh the law pages: `python scripts/fetch_all.py` (about 2 minutes, one request per second), then `python -m lexwatch baseline` to hash every article for the next comparison.

## Cost

One full pass over the 20 flags took about 150 LLM calls. Run 2 alone used 120 calls and 438,228 input tokens across 36 agent runs. Gemini's free tier allows 500 requests per day per model, so a daily schedule fits, but debugging the agent six times in one day did not. Details in [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## SDK findings

Building this surfaced 14 findings in OpenMinion. Two are new and confirmed by the maintainer:

| Finding | Issue | State |
|---|---|---|
| `web.fetch` turns every accented character of a legacy-encoded page into U+FFFD (planalto.gov.br serves windows-1252 with no charset) | [openminion#1247](https://github.com/openminion/openminion/issues/1247) | confirmed, kept high priority by the maintainer. Our first fix (a WHATWG label table, on [`fix/1247-html-meta-charset`](https://github.com/lavinialencar/openminion/tree/fix/1247-html-meta-charset)) was judged broader than the bug and is paused; a narrower meta-only option is proposed on the issue, no code until it is approved |
| answering a confirmation with "sim", "ok" or "approve" silently drops the pending write | [openminion#1248](https://github.com/openminion/openminion/issues/1248) | confirmed; fix design still under discussion on the issue, no code |

All 13, with repro scripts and logs: [`sdk-findings/FINDINGS.md`](sdk-findings/FINDINGS.md). Which SDK blocks we used, probed or skipped: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md).

## Layout

| Path | What |
|---|---|
| `lexwatch/` | `check.py` (deterministic checks), `agent.py` (OpenMinion agent and tools), `sources.py` (fetch and charset sniffing), `lawtext.py` (article parser), `citations.py` (citation parser) |
| `tests/` | offline tests, including a real planalto page fixture and the `queue_review` guards |
| `data/` | citations, law snapshots, amending acts |
| `out/` | run logs, review JSON, final verdicts |
| `scripts/` | extract citations from the guides, fetch the law pages |
| `sdk-findings/` | FINDINGS.md, probe scripts and sanitized logs, offline repros, the text posted on the issues |

## License

MIT. The law texts in `data/` are official acts of the Brazilian federal government, which Brazilian copyright law (Lei 9.610/1998, art. 8, IV) leaves outside copyright.
