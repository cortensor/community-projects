"""Which jobs may feed reputation: canary jobs, offline (echo) jobs, jobs whose roster lists an echo
worker or judge, and blocked jobs never do."""
from __future__ import annotations

ECHO = "echo"


def is_canary_job(job: dict) -> bool:
    """True when job.json carries a canary marker (the key's presence is what counts)."""
    return "canary" in job


def has_echo_member(job: dict) -> bool:
    """True when job.json's roster lists an echo worker or judge (a blocked echo job is not
    marked offline, so the offline flag alone does not catch it). Unreadable rosters count as echo."""
    roster = job.get("roster")
    if not isinstance(roster, dict):
        return True
    for key in ("workers", "judges"):
        members = roster.get(key) or []
        if not isinstance(members, list):
            return True
        for m in members:
            provider = m.get("provider") if isinstance(m, dict) else None
            if not isinstance(provider, str) or provider.strip().lower() == ECHO:
                return True
    return False


def counts_for_reputation(job: dict, status: str | None = None) -> bool:
    """`status` is result.json's status; a blocked job ran no review and never counts."""
    return (not is_canary_job(job) and job.get("offline") is not True and not has_echo_member(job)
            and status != "blocked")
