# SpecDrift — Project Status

- **Version:** `0.1.0`
- **Runtime:** `openminion==0.1.25` (Python 3.11 / 3.12+)
- **License:** MIT
- **CI / Tests:** `4/4` unit & negative-gate tests passing (`pytest -v tests/test_specdrift.py`)
- **Upstream OpenMinion Contribution:**
  - Bug Report Issue: [openminion/openminion#1038](https://github.com/openminion/openminion/issues/1038)
  - Substantive Fix PR (`16/16` unit tests passing): [openminion/openminion#1039](https://github.com/openminion/openminion/pull/1039)

## Completed Milestones
- [x] Deterministic Python AST vs Markdown contract drift engine (`PHANTOM_EXPORT`, `UNDOCUMENTED_EXPORT`, `CLI_FLAG_DRIFT`, `VERSION_MISMATCH`)
- [x] OpenMinion `0.1.25` `Agent` + `@tool` (`READ_ONLY` + `WRITE_SAFE`) + `output_type=DriftAuditReport`
- [x] Bounded `subagent()` verification + `ActionPolicy` `approval_callback` workspace-confined patching
- [x] Durable `session_id` multi-turn resume + `run_stream()` telemetry
- [x] Portable `openminion.MemoryBundle` baseline snapshots & regression diff (`IMPROVED` / `REGRESSED` / `STABLE`)
- [x] Live side-by-side model benchmark (`gemini/gemma-4-31b-it` vs `gemini/gemini-3-flash-preview`)
- [x] Zero-install GitHub Pages interactive workbench + 1080p demo video

## Known Limitations
- Python AST scanning covers `pyproject.toml`, `__all__`, top-level `def`/`class`, and `argparse`/`click`/`typer` flags; dynamic runtime-generated exports (`__getattr__`) are noted as heuristic gaps.
- Live Cortensor Portal hosted-model access was not yet provisioned for our account during this sprint; all live model runs were executed against an OpenAI-compatible gateway running real **Gemma 4 31B (`gemini/gemma-4-31b-it`)** and **Gemini 3 Flash**, with drop-in `--base-url` compatibility for Cortensor Portal/Router.
