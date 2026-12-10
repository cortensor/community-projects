# SpecDrift — Project Status

- **Version:** `0.1.0`
- **Runtime:** `openminion==0.1.25` (Python 3.11 / 3.12+)
- **License:** MIT
- **CI / Tests:** `14/14` unit & integration tests passing (`pytest -v tests/`)
- **Upstream OpenMinion Contribution:**
  - Bug Report Issue: [openminion/openminion#1038](https://github.com/openminion/openminion/issues/1038)
  - Substantive Fix PR (`16/16` unit tests passing): [openminion/openminion#1039](https://github.com/openminion/openminion/pull/1039)

## Completed Milestones
- [x] Deterministic Python AST vs Markdown contract drift engine (`PHANTOM_EXPORT`, `SIGNATURE_DRIFT`, `UNDOCUMENTED_EXPORT`, `CLI_FLAG_DRIFT`, `VERSION_MISMATCH`)
- [x] OpenMinion `0.1.25` `Agent` + `@tool` (`READ_ONLY` + `WRITE_SAFE`) + `output_type=DriftAuditReport`
- [x] Bounded `subagent()` verification + `ActionPolicy` `approval_callback` workspace-confined patching
- [x] Durable `session_id` multi-turn resume + `run_stream()` telemetry
- [x] Portable `openminion.MemoryBundle` baseline snapshots & regression diff (`IMPROVED` / `REGRESSED` / `STABLE`)
- [x] Live side-by-side model benchmark (`ag/gemini-4-hydrogen-low`, `gemini/gemini-3.5-flash-lite`, `oc/hy4-flash-free` rate-limit probe, `gemini/gemma-4-31b-it` timeout probe)
- [x] Zero-install GitHub Pages interactive workbench + 1080p demo video

## Known Limitations
- Python AST scanning covers `pyproject.toml`, `__all__`, top-level `def`/`class`, function signatures vs Markdown Python blocks, and `argparse`/`click`/`typer` flags; dynamic runtime-generated exports (`__getattr__`) are noted as heuristic gaps.
- Live Cortensor Portal hosted-model access was not yet provisioned for our account during this sprint; all live model runs were executed against an OpenAI-compatible gateway (`http://127.0.0.1:20128/v1`) via `compat_proxy`, with drop-in `--base-url` compatibility for Cortensor Portal/Router. Note that `gemini/gemma-4-31b-it` timed out after `150s` in the multi-step OpenMinion tool loop, and `gemini/gemini-3.5-flash-lite` stalled at `task_entry.py:173` with `0` tool calls.
