# Cortensor Hackathon #5 — submission pack

Everything a submitter needs, ready to paste.

* Public repository: https://github.com/drchamchi2-oss/cassette
* Demo video (3:03, unlisted, link-only): https://youtu.be/BksLnSni3hI
* Submission PR: `apps/cassette` in a pull request to `cortensor/community-projects`

## Pull request text (to the Hackathon #5 submission repository)

> **cassette — record once against a real model, replay forever without one**
>
> OpenMinion agents are hard to test: one turn is several model calls plus tool calls, and the
> runtime writes run ids and clocks into its own prompts, so two identical runs never send
> identical requests. `cassette` records a real run through a local proxy and replays it in CI
> with no model, no network and no API key, and it fails the build when a prompt drifts.
>
> * **Project:** <https://github.com/drchamchi2-oss/cassette>
> * **Demo (3:03):** <https://youtu.be/BksLnSni3hI>
> * **Run it:** `pip install openminion`, then `python -m cassette record --dir runs/demo -- python -m openminion run "…"` and `python -m cassette replay --dir runs/demo -- …`
> * **Tests:** `python -m unittest discover -s tests` — 7 tests, no model, no network.
>
> **OpenMinion SDK workflow used.** `Agent(instructions=…, tools=[…], output_type=Briefing)` with
> four `@tool` functions (three `min_scope="READ_ONLY"`, one `dangerous=True` behind
> `approval_callback`), a per-run `providers.ollama.base_url` override that points the runtime at
> the cassette proxy, and session/thread persistence across turns. The recording in
> `runs/triage-c` is a real 8-call turn of that agent on a local Qwen3-0.6B.
>
> **Building blocks tested:** see `BUILDING_BLOCKS_TESTED.md` (10 blocks, 6 defects with
> reproduction paths).
> **What we learned:** see `WHAT_WE_LEARNED.md` (7 concrete requests for the runtime).
>
> **No Portal or Gemma4 access was used**; the model was a local Ollama instance, which the rules
> allow without penalty.

## Numbers to quote

| item | value | evidence |
|---|---|---|
| record (real model, 3 calls) | 51.33 s | `runs/demo/meta.json` |
| replay (no model, same 3 calls) | 21.27 s | `runs/demo-replay/meta.json` |
| output hash, both runs | `db1f4a93c5d9f1cf…` | `cassette compare runs/demo runs/demo-replay` |
| tool-using agent turn | 8 calls, 100.5 s | `runs/triage-c/meta.json` |
| drift failure | exit 2, first diverging user message printed | `runs/demo-drift/meta.json` |
| tests | 7 OK, no network | `python -m unittest discover -s tests` |
| demo video | 1920×1080, 30 fps, 183 s | `ffprobe downloads/cassette_demo.mp4` |

## Environment the numbers come from

openminion 0.1.25 · Python 3.12 · Ollama 0.40.21 (CPU only) · Qwen3-0.6B Q5_K_M · 4 cores,
3.8 GB RAM, no GPU.

Nothing in the repository contains credentials: the throwaway key used for the video is not
stored, and the cassettes contain only model requests and responses.
