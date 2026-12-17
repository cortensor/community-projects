# What We Learned — VetMinion (Cortensor Hackathon #5)

Actionable feedback from building a real agent on OpenMinion 0.1.26 in one
session. Ordered by impact on the next builder.

## 1. The closure judge silently vetoes echo/demo turns
A turn whose tools all succeeded still ends as "closure judgment unavailable;
turn marked unverified and stopped" under the echo provider, because the
judge structured call cannot be answered by echo. The final answer is
replaced by the notice, so `output_type` coercion fails downstream.
**Fix:** skip/auto-satisfy the judge for demo providers, and document the
judge contract (`purpose="judge"`, expected fields, `final_answer` wins).
Anyone writing a test double currently has to reverse-engineer this.

## 2. Tool outputs are wrapped and truncated — document the contract
Tool return values arrive as `{"data": <value>}`, large outputs are truncated
in the model context (~1.2k chars observed), and tool messages carry
`name=None` (correlation only via `tool_call_id`). Our first design passed
listing text and facts JSON through tools and broke in three distinct ways.
**Fix:** document wrapping + truncation limits, and bless the
reference-based pattern (return an id + preview, keep payloads server-side)
in the tool-authoring docs. A `tool_output` size hint in `@tool` would help.

## 3. No first-class fake provider for tests
Echo never emits tool calls, so offline testing of any tool-using agent
requires monkeypatching `EchoProvider.complete` (we did; see `offline.py`).
**Fix:** ship a scripted provider (`openminion[testing]`?) that replays
tool calls and judge replies from a script. Every hackathon builder hits
this; a shared fake would raise submission quality across the board.

## 4. Free-tier model selection is a footgun
The `zai` preset recommends `glm-5.2` (paid). The free `glm-4.7-flash`
(function calling + structured output) is the realistic zero-budget path but
must be selected explicitly. **Fix:** mark free-tier models in
`setup --list-providers` output and in preset metadata; warn when a setup
selects a paid default while a free sibling exists.

## 5. Config/state roots are easy to nest by accident
`config init` writes `./.openminion/agents.json` (CWD-relative) while `setup`
writes `$OPENMINION_HOME/.openminion/agents.json`; `OPENMINION_DATA_ROOT`
does not choose the config path. With a relative `--home` we produced
`demo/home/demo/home/...`. **Fix:** resolve and echo absolute config/state
paths in every command's output (setup already prints some), and warn when
CWD-relative init lands inside an existing home.

## 6. `setup --provider echo` fails; `config init` is the only echo path
Minor, but the split is surprising. **Fix:** accept `echo` in setup (it is
the documented credential-free tour path) or point the error at `config init`.

## 7. Structured finals get an `openminion: ` prefix
`result.text` for a structured turn is prefixed, so user-side
`model_validate_json(result.text)` fails while SDK coercion succeeds via
JSON-object recovery. **Fix:** don't prefix when `output_type` is set, or
document that `result.output` is the only supported structured surface.

## 8. Hackathon submission channel is unfindable from public pages
The docs page (updated 2026-10-07) still says the dedicated submission
repository "will be announced before kickoff" with TBD dates, while DoraHacks
shows kickoff Oct 16 and a Dec 18 deadline. No submission repo exists in the
cortensor/ or openminion/ GitHub orgs (checked 11 Dec 2026); DoraHacks lists
27 submissions, so BUIDL appears to be the channel, but the PR instruction
points nowhere. **Fix:** publish the submission repo URL (or state "BUIDL
only") on both pages. Builders should not have to guess where to submit.

## What worked well (keep it)
- The typed `Agent` facade + Pydantic `output_type` + approval callback is a
  genuinely pleasant API; exact-bytes approval took ~20 lines.
- Read-only tool scopes behaving without prompts under the default policy is
  the right default.
- `doctor --check-turn --json` and readiness labeling echo as `demo` (not
  `ready`) is honest diagnostics.
- Provider error messages preserve the original exception type, which made
  completer bugs debuggable.
- Deterministic-tool grounding + model explanation is a strong pattern on
  this runtime: tools produce evidence, the rubric decides, the model
  narrates. VetMinion's verdicts are reproducible offline and explainable
  online.
