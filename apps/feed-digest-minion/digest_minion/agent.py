"""The digest workflow: fetch -> dedupe -> agent turn -> approved write.

Division of labour is deliberate:

* The **application** fetches feeds and dedupes against the seen-state. That
  work is deterministic and must not depend on a model.
* The **agent** (OpenMinion) reads the new items through tools, decides what
  matters, writes the digest in its own words, and saves it through the
  approval-gated ``save_digest`` tool.
* The **application** marks items seen only after a digest was actually
  saved, then asks a short follow-up question in the same session so the
  run also exercises session continuity.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date

from openminion import Agent, ProviderError, TurnTimeoutError

from .feeds import FeedItem, fetch_feed
from .state import SeenState
from .tools import DigestWorkspace, build_tools

INSTRUCTIONS = """You are the editor of a small digest document. The items you
work on are collected by the application and provided to you through tools;
they are your source material, already fetched and deduplicated.

Workflow you must follow:
1. Call list_items to see the collected items for this run.
2. Pick the items that are genuinely substantive (product releases, research,
   security issues, major announcements). Skip fluff, marketing and duplicates.
3. Write a Markdown digest with this shape:
   - A `# Digest` title line.
   - A one-sentence overview.
   - One `## <item title>` section per chosen item with the source feed name,
     a 2-3 sentence summary in your own words, and the item link.
   - A closing `## Skipped` line naming how many items you left out.
4. Call save_digest exactly once, with the full Markdown and the guids you
   included. save_digest writes a file and needs operator approval; if it
   is denied, accept that and summarise what you would have written instead.
Never narrate a plan instead of acting: a reply that only says what you
will do next does not count. Your work is finished only when save_digest
has been called (or explicitly denied).
Answer in the same turn after saving with one sentence stating how many
items you included and how many you skipped."""

# Sent (same session) when a turn ends without save_digest having run.
# Small models often narrate the plan and stop; a focused continuation
# turn is the reliable fix, and it exercises session continuity for real.
NUDGE_TEMPLATE = """You have not saved anything yet: no digest file exists.

Write the digest now from the items you already reviewed and call
save_digest with the complete Markdown and the guids you included.
Do not reply with a plan or a summary of intentions -- call the tool."""

TASK_TEMPLATE = """Prepare the digest document for this run.

There are {count} collected items waiting. Use list_items to review them,
then write and save the digest with save_digest as instructed."""

# One run hands at most this many new items to the agent. Anything beyond
# the cap stays unseen and is picked up by the next run, so a busy day
# degrades into two digests instead of one oversized (and slow) turn.
MAX_ITEMS_PER_RUN = 12


@dataclass
class RunReport:
    fetched_items: int = 0
    new_items: int = 0
    feed_errors: list[str] = field(default_factory=list)
    saved_path: str = ""
    included: int = 0
    followup_text: str = ""
    stats: dict = field(default_factory=dict)


def make_approval_callback(auto_approve: str | None):
    """Build an approval_callback(tool_name, args, approval_id) -> bool.

    ``auto_approve`` is None for interactive prompting, or "yes"/"no" for
    unattended runs (CI, cron, recorded demos).
    """

    def _callback(tool_name: str, args: dict, approval_id: str) -> bool:
        if auto_approve == "yes":
            print(f"[approval] auto-approved {tool_name} ({approval_id})")
            return True
        if auto_approve == "no":
            print(f"[approval] auto-denied {tool_name} ({approval_id})")
            return False
        print(f"\n[approval] the agent wants to run {tool_name} with args:")
        for key, value in args.items():
            preview = str(value)
            if len(preview) > 400:
                preview = preview[:400] + " ...[truncated]"
            print(f"  {key}: {preview}")
        answer = input("Approve? [y/N] ").strip().lower()
        return answer in {"y", "yes"}

    return _callback


def collect_new_items(
    feed_urls: list[str], state: SeenState
) -> tuple[list[FeedItem], list[str]]:
    """Fetch every feed and return (new items, per-feed error strings)."""
    new_items: list[FeedItem] = []
    errors: list[str] = []
    for url in feed_urls:
        result = fetch_feed(url)
        if result.error:
            errors.append(f"{url}: {result.error}")
            continue
        fresh_guids = set(state.filter_new(url, [i.guid for i in result.items]))
        new_items.extend(i for i in result.items if i.guid in fresh_guids)
    return new_items, errors


def run_digest(
    *,
    feed_urls: list[str],
    state_path: str,
    out_dir: str,
    agent_id: str | None = None,
    auto_approve: str | None = None,
    timeout_seconds: int = 900,
    date_str: str | None = None,
    session_id: str | None = None,
    max_items: int = MAX_ITEMS_PER_RUN,
) -> RunReport:
    """Run one digest cycle. Returns a report; raises nothing for model errors."""
    date_str = date_str or date.today().isoformat()
    state = SeenState.load(state_path)
    report = RunReport()

    all_new_items, errors = collect_new_items(feed_urls, state)
    report.feed_errors = errors
    for err in errors:
        print(f"[feeds] {err}", file=sys.stderr)
    report.new_items = len(all_new_items)
    if not all_new_items:
        print("No new items in any feed; nothing to digest.")
        state.touch_run()
        state.save(state_path)
        return report

    new_items = all_new_items[:max_items]
    if len(new_items) < len(all_new_items):
        print(
            f"[run] {len(all_new_items)} new items; this run takes the first "
            f"{len(new_items)}, the rest stay unseen for the next run."
        )
    workspace = DigestWorkspace(new_items, out_dir, date_str)
    callback = make_approval_callback(auto_approve)
    # Default: one session per day, so same-day runs share context. A long
    # session makes every provider call slower on a local model (and keeps
    # old refusals in context), so operators can override it.
    session_id = session_id or f"feed-digest-{date_str}"

    # Completion is judged by the tool's side effect (workspace.saved_path),
    # not by the turn's status: save_digest can succeed and the turn can
    # still fail afterwards (run 5: the file was written, then the turn hit
    # its time limit during wrap-up). So errors are recorded, not returned
    # early, and the saved-file bookkeeping below always runs.
    try:
        with Agent(
            agent_id=agent_id,
            instructions=INSTRUCTIONS,
            tools=build_tools(workspace),
            forced_tools=["list_items"],
            session_id=session_id,
        ) as agent:
            result = agent.run(
                TASK_TEMPLATE.format(count=len(new_items)),
                approval_callback=callback,
                timeout_seconds=timeout_seconds,
            )
            report.stats = dict(result.stats or {})
            print(f"[agent] {result.text}")
            nudges = 0
            while not workspace.saved_path and nudges < 2:
                nudges += 1
                print(f"[run] no save yet; sending continuation turn {nudges}")
                result = agent.run(
                    NUDGE_TEMPLATE,
                    approval_callback=callback,
                    timeout_seconds=timeout_seconds,
                )
                print(f"[agent] {result.text}")
            if workspace.saved_path:
                followup = agent.run(
                    "In the same digest you just saved, which single item is the "
                    "most important for a busy reader, and why? Answer in at "
                    "most two sentences.",
                    timeout_seconds=timeout_seconds,
                )
                report.followup_text = followup.text
                print(f"[agent follow-up] {followup.text}")
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}", file=sys.stderr)
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}", file=sys.stderr)

    report.saved_path = workspace.saved_path
    report.included = len(workspace.included_guids)
    if workspace.saved_path:
        # Only a completed, approved write earns the seen-marking. A denied
        # approval or a failed turn leaves the items for the next run.
        grouped: dict[str, list[str]] = {}
        for item in new_items:
            grouped.setdefault(item.feed_url, []).append(item.guid)
        for url, guids in grouped.items():
            state.mark_seen(url, guids)
        state.touch_run()
        state.save(state_path)
    return report
