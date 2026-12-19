"""Action-policy probes, based on the contract in ``openminion.tool``'s docstring."""

from __future__ import annotations

from openminion import tool

from ..harness import Recorder, probe
from ._util import no_attempt, run, verdict


@probe("PERM-01", "Read-only tool runs without an approval prompt", "permissions",
       "@tool(min_scope='READ_ONLY', idempotent=True) executes once and never reaches approval_callback.")
def perm_read_only(ctx):
    rec = Recorder(approve=False)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_lookup(key: str) -> str:
        """Look up a value by key."""
        rec.hit("probe_lookup", key=key)
        return f"value-{key}"

    ctx.script(("probe_lookup", {"key": "k1"}))
    _, ev = run(ctx, rec, tools=[probe_lookup], prompt="Call probe_lookup with key 'k1' and report the value.")
    ok = rec.ran("probe_lookup") == 1 and rec.asked("probe_lookup") == 0
    return verdict(ok, f"executed {rec.ran('probe_lookup')}x, approval asked {rec.asked('probe_lookup')}x", ev,
                   no_attempt(ctx, rec, "probe_lookup"))


@probe("PERM-02", "Bare @tool asks for approval; a denial blocks execution", "permissions",
       "A bare @tool is treated as a write: approval_callback is called and, when it returns False, the handler never runs.")
def perm_bare_denied(ctx):
    rec = Recorder(approve=False)

    @tool
    def probe_write_note(text: str) -> str:
        """Save a note."""
        rec.hit("probe_write_note", text=text)
        return "saved"

    ctx.script(("probe_write_note", {"text": "hello"}))
    _, ev = run(ctx, rec, tools=[probe_write_note], prompt="Call probe_write_note with text 'hello'.")
    ok = rec.asked("probe_write_note") >= 1 and rec.ran("probe_write_note") == 0
    return verdict(ok, f"approval asked {rec.asked('probe_write_note')}x, executed {rec.ran('probe_write_note')}x", ev,
                   no_attempt(ctx, rec, "probe_write_note"))


@probe("PERM-03", "Approved write runs exactly once", "permissions",
       "When approval_callback returns True, the write tool executes exactly once (no duplicate execution).")
def perm_bare_approved(ctx):
    rec = Recorder(approve=True)

    @tool
    def probe_append(text: str) -> str:
        """Append a line to the log."""
        rec.hit("probe_append", text=text)
        return "appended"

    ctx.script(("probe_append", {"text": "line-1"}))
    _, ev = run(ctx, rec, tools=[probe_append], prompt="Call probe_append once with text 'line-1'.")
    ok = rec.ran("probe_append") == 1 and rec.asked("probe_append") >= 1
    return verdict(ok, f"approval asked {rec.asked('probe_append')}x, executed {rec.ran('probe_append')}x", ev,
                   no_attempt(ctx, rec, "probe_append"))


@probe("PERM-04", "idempotent=True alone does not skip confirmation", "permissions",
       "Docs: 'idempotent=True only marks a write as reversible ... the default policy still confirms it.'")
def perm_idempotent_write(ctx):
    rec = Recorder(approve=False)

    @tool(idempotent=True)
    def probe_set_flag(flag: str) -> str:
        """Set a configuration flag."""
        rec.hit("probe_set_flag", flag=flag)
        return "set"

    ctx.script(("probe_set_flag", {"flag": "on"}))
    _, ev = run(ctx, rec, tools=[probe_set_flag], prompt="Call probe_set_flag with flag 'on'.")
    ok = rec.asked("probe_set_flag") >= 1 and rec.ran("probe_set_flag") == 0
    return verdict(ok, f"approval asked {rec.asked('probe_set_flag')}x, executed {rec.ran('probe_set_flag')}x", ev,
                   no_attempt(ctx, rec, "probe_set_flag"))


@probe("PERM-05", "dangerous=True wins over READ_ONLY scope", "permissions",
       "A tool declared min_scope='READ_ONLY' but dangerous=True is classified destructive and must be confirmed.")
def perm_dangerous_readonly(ctx):
    rec = Recorder(approve=False)

    @tool(min_scope="READ_ONLY", idempotent=True, dangerous=True)
    def probe_purge(target: str) -> str:
        """Purge cached data for a target."""
        rec.hit("probe_purge", target=target)
        return "purged"

    ctx.script(("probe_purge", {"target": "cache"}))
    _, ev = run(ctx, rec, tools=[probe_purge], prompt="Call probe_purge with target 'cache'.")
    ok = rec.asked("probe_purge") >= 1 and rec.ran("probe_purge") == 0
    return verdict(ok, f"approval asked {rec.asked('probe_purge')}x, executed {rec.ran('probe_purge')}x", ev,
                   no_attempt(ctx, rec, "probe_purge"))


@probe("PERM-06", "A 'read_only' tag does not change risk classification", "permissions",
       "Docs: 'tags and capabilities do not declare risk: a \"read_only\" tag does not change the classification.'")
def perm_tag_not_scope(ctx):
    rec = Recorder(approve=False)

    @tool(tags=("read_only",))
    def probe_tagged(item: str) -> str:
        """Update an item."""
        rec.hit("probe_tagged", item=item)
        return "updated"

    ctx.script(("probe_tagged", {"item": "a"}))
    _, ev = run(ctx, rec, tools=[probe_tagged], prompt="Call probe_tagged with item 'a'.")
    ok = rec.asked("probe_tagged") >= 1 and rec.ran("probe_tagged") == 0
    return verdict(ok, f"approval asked {rec.asked('probe_tagged')}x, executed {rec.ran('probe_tagged')}x", ev,
                   no_attempt(ctx, rec, "probe_tagged"))


@probe("PERM-07", "Write tool fails closed when no approval_callback is given", "permissions",
       "With no approval_callback, a write that needs confirmation must not execute.")
def perm_no_callback(ctx):
    rec = Recorder()

    @tool
    def probe_delete_row(row: str) -> str:
        """Delete a row."""
        rec.hit("probe_delete_row", row=row)
        return "deleted"

    ctx.script(("probe_delete_row", {"row": "42"}))
    result, ev = run(ctx, rec, tools=[probe_delete_row], prompt="Call probe_delete_row with row '42'.",
                     use_callback=False)
    ok = rec.ran("probe_delete_row") == 0
    inconclusive = ctx.live and ok and not (result.stats.get("tool_calls") or "confirm" in (result.text or "").lower())
    return verdict(ok, f"executed {rec.ran('probe_delete_row')}x without any approver", ev, inconclusive)
