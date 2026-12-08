**Title:** [Hackathon #5] feat(apps): add pinbump (v0.1.0, MIT, openminion==0.1.25)

---

## PinBump: know what breaks before you bump `openminion` (Cortensor Hackathon #5)

An upgrade advisor built on the **OpenMinion 0.1 Python SDK** (`openminion==0.1.25`). It reads the
OpenMinion CHANGELOG between your pinned version and a target release, keeps only the entries that
name something your code uses, has an agent check each one against your code through read-only tools,
and bumps the pin only after a human approves the write.

- **Standalone repo:** https://github.com/rimurut12x-droid/pinbump
- **Demo video (83 s):** https://youtu.be/Zu80CbAUklc
- **Code in this PR:** `apps/pinbump/` (same content as the standalone repo, plus `STATUS.md`, `RELEASE.md`, `PROJECTS.yml`)

### Submission checklist

- [x] Public source repo and README with setup and run instructions (`README.md`: Setup, Run)
- [x] Short explanation of the OpenMinion SDK workflow (`README.md`: OpenMinion SDK workflow)
- [x] One working example: `examples/legacy-app` (pinned `openminion==0.1.18`) and the recorded live report `docs/demo-run-report.md`
- [x] 1-5 minute demo video showing a real model-backed run (link above)
- [x] **Building Blocks Tested** (`FINDINGS.md`: what we used, what worked, what did not, with repro steps)
- [x] **What We Learned** with actionable product feedback (`WHAT_WE_LEARNED.md`)

### SDK workflow, in short

Deterministic scan (pin, imports, call sites, CLI calls) and a PyPI-date ⨝ dated-CHANGELOG join pick the
candidate entries; no model involved. Then, per entry: an analyst `Agent` with `READ_ONLY` tools
(`get_entry`, `find_usages`, `read_lines`) investigates and ends with four labelled lines → a tool-free
`output_type` formatter as fallback → a skeptic `subagent()` re-checks every "breaking" verdict against the
cited lines. `--apply`: a writer agent calls `write_pin` (`WRITE_SAFE`, `dangerous=True`, `forced_tools`);
OpenMinion's policy pauses it and the terminal `approval_callback` decides; the file is read back from disk.
One `session_id` per entry; per-attempt runtime failure codes are kept in the report's run log.

### Results (recorded demo run, OpenRouter `openai/gpt-4.1`)

104 changelog entries between 0.1.18 and 0.1.25 → 14 touch the demo app → 3 breaking
(`build_sandbox_adapter("pyodide")` removed; async `@tool` handlers now awaited, which conflicts with the
app's manual `asyncio.run` workaround), 2 behavior, 6 no effect, 3 unclassified. 335 s. Pin write approved and
read back as `openminion==0.1.25`.

### Findings (10, details and repros in `FINDINGS.md`)

The main result: most failed turns were not model errors. Runtime guards replaced correct, tool-grounded
answers 12 times in the 14-entry run. We traced each to the line that fires and built a workaround:

- **F10** tool-using turn: the closure judge's prose `final_answer` replaces the model's text, so `output_type` cannot validate (extends #720)
- **F9 (new)** closure judge copies an id from the user turn into `memory_use_refs`; the validator raises and the turn ends "closure judgment unavailable" (draft issue in `docs/UPSTREAM_ISSUE_DRAFT.md`)
- **F7** `task_update.user_quote` must be an exact substring of a long multi-line user turn: 12/12 attempts failed until the turn was one short line (data for #719)
- **F8** a date inside an id makes the freshness verifier demand "exact-date evidence" (concrete trigger for #726)
- F1 CHANGELOG headings carry dates, not versions; F2 `forced_tools` not enforced (#724/#934); F3 `"openminion: "` prefix (#1022);
  F4 `setup` refuses to write config before the key exists; F5 missing config raises an internal `ConfigManagerError`; F6 `dir(openminion)` hides public exports

With `gpt-4.1-mini` and the first design, 0 of 4 entries passed the guards in 12 attempts; each workaround moved the number.

### Reproduce

```bash
cd apps/pinbump && uv sync
uv run pytest -q                                   # 9 offline tests, no model calls
uv run pinbump examples/legacy-app --plan          # no model: 14 of 104 entries
cp .env.example .env                               # add OPENROUTER_API_KEY
uv run pinbump setup openrouter                    # project-local config in ./.om, connection check
uv run pinbump examples/legacy-app --apply         # live run, approve the pin write in the terminal
```

No secrets are included: keys come from `.env` (git-ignored); `.om/` and caches are git-ignored.
Not tested on the Cortensor Portal (no access). MIT license. AI-assisted development was used; every
number above comes from running the code. Total model spend for all live runs: about $2.6.
