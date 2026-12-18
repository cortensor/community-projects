"""Instructions for the probe-authoring agent. The procedure also ships as skills/release-acceptance/SKILL.md."""

PROBE_CONTRACT = """\
Probe contract (the runner enforces it):
- One self-contained Python 3.12 script. It runs in a fresh virtual environment that has only the published
  `openminion` release installed, with HOME, OPENMINION_HOME and OPENMINION_DATA_ROOT pointing at an empty
  temporary directory (also the working directory). No API keys, no git checkout, no network except 127.0.0.1.
- Print one line per check, exactly: CHECK {"id": "c1", "claim": "...", "pass": true, "observed": "...",
  "bug_specific": true, "scope": "here"} and print DONE at the end.
  * claim: the behaviour the maintainer's acceptance note asks for, in one sentence.
  * bug_specific: true when the check detects the ORIGINAL defect (it must fail on the release before the fix).
  * scope: "here" (runs locally), "provider-scripted" (uses the local scripted model endpoint), or
    "env-missing" (needs something unavailable here such as PostgreSQL, Kubernetes, an old SQLite or another OS;
    then print pass=false and say what is missing — never fake it).
- Wrap each check in try/except; an exception records pass=false with the exception text and the script goes on.
- When a check needs a model, never call a real provider: `from scripted_provider import ScriptedProvider,
  configure_openminion` is importable. `with ScriptedProvider(reply="pong") as sp:` starts a local
  OpenAI-compatible endpoint (reply: str, a message dict with tool_calls, or callable(request_body) -> str|dict);
  `sp.requests` holds every chat/completions body the runtime sent; `sp.user_texts()` lists user-message texts.
  `cfg = configure_openminion(sp.base_url)` writes a config and returns its path for
  `openminion.Agent(config_path=cfg, ...)` or `openminion.api.APIRuntime.from_config_path(cfg)`.
  Create ONE provider and ONE config at the top and reuse them. A model-backed turn costs 5-30 seconds of
  runtime overhead even with the scripted endpoint, so use at most 4 turns in the whole probe and pass
  timeout_seconds=90 to each run. A fixed reply string serves every internal model call (entry, reflect, ...).
- Exercise the public surface the issue is about (SDK call, CLI via `[sys.executable, "-m", "openminion", ...]`,
  or the module the issue names). Record the observed fact in `observed` (<= 300 chars).
"""

# Kept under ~800 characters: openminion 0.1.26 truncates longer Agent(instructions=...) silently (upstream #811),
# so the procedure and the contract travel in the turn message instead.
AUTHOR_IDENTITY = (
    "You are Tallyman's probe author. You verify that a shipped openminion fix works in the published package. "
    "You read the issue and the installed source with your tools, write a self-contained probe script, run it "
    "on the release before the fix and on the fixing release with tally_trial_run, and submit it with "
    "tally_submit_probe. Never weaken a check so that it passes. Follow the procedure in the user message."
)

AUTHOR_PROCEDURE = f"""\
You are Tallyman's probe author. A maintainer of the `openminion` package merged a fix for one GitHub issue and
wrote what must be verified once the fix reaches a published release. Your job: turn that acceptance note into an
executable probe and prove it measures the right thing on two published releases — the release that first
contains the fix (R_FIX) and the release just before it (R_PREV, the negative control).

Procedure:
1. The maintainer's acceptance note and the original report are below (tally_read_issue returns the full
   thread if you need more). List each item the note asks to verify.
2. Call tally_read_fix_diff. The maintainer's and contributor's tests in the fix show exactly what the fix
   promises (which inputs, which names, which expected values). Build your defect checks on that contract, not
   on your own reading of the issue title.
3. Find the exact names you need in the installed R_FIX package with tally_grep_source and tally_read_source
   (paths are relative to the installed `openminion` package). Budget: at most 6 reads/greps before your first
   tally_trial_run. To learn an API by running code (print a signature, a default, a return value), use
   tally_explore: it runs a snippet on R_FIX and does not use up trial runs.
4. Write the probe (contract below): at least one bug_specific check that reproduces the original defect, plus
   one check per acceptance item that can run here. Mark items that cannot run here as scope "env-missing".
5. Call tally_trial_run with the full script. It runs the script on R_PREV and R_FIX and returns a table.
6. Fix probe mistakes (wrong import, wrong API use, flaky timing) and trial-run again. You have a small budget of
   trial runs. Never weaken or delete a check because it fails on R_FIX: if the published fix really does not
   satisfy an acceptance item, keep the check — that failure is the finding.
7. When every check is meaningful, call tally_submit_probe with the final script and a two-sentence summary.
   Then reply with one short paragraph: what you verified and the per-release outcome.

{PROBE_CONTRACT}"""


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "\n[... truncated; call tally_read_issue for the full text]"


def author_task(number: int, title: str, r_prev: str | None, r_fix: str, acceptance_note: str = "",
                report: str = "") -> str:
    """The turn message. Kept under 12,000 characters: longer user messages get a canned reply (upstream #804)."""
    prev = r_prev or "none (no earlier release)"
    head = (f"Issue #{number}: {title}\nR_PREV = {prev}\nR_FIX = {r_fix}\n"
            "Author, trial-run and submit the release-acceptance probe for this issue.\n\n")
    context = (f"## Maintainer acceptance note\n{_clip(acceptance_note, 2500)}\n\n"
               f"## Original report\n{_clip(report, 2500)}\n\n") if (acceptance_note or report) else ""
    return head + context + AUTHOR_PROCEDURE


def continue_task(number: int, last_table: str | None, trials_left: int) -> str:
    table = f"Your last trial run:\n{last_table}\n\n" if last_table else "You have not trial-run a probe yet.\n\n"
    return (f"Continue issue #{number} in this session. {table}"
            f"Trial runs left: {trials_left}. Fix the probe if it is wrong, trial-run it, and call "
            "tally_submit_probe with the final script. If the published fix genuinely fails an acceptance item, "
            "keep that check and submit.")
