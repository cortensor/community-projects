"""Open OpenMinion issues that MinionProbe probes reproduce (checked 2026-12-18).

A probe listed here is a regression check for an issue someone already reported:
add evidence to that issue instead of filing a new one. When the fix ships in a
published package, the probe should turn green.
"""

UPSTREAM = {
    "DELEG-04": ["#774", "#776"],
    "DELEG-05": ["#774", "#776"],
    "TOOL-05": ["#719", "#870"],
}

# Observed in live runs rather than by a deterministic probe.
LIVE_ONLY = {
    "closure judgment unavailable": ["#1021"],
    "Groq preset default model 404": ["#1019"],
}


def upstream_for(probe_id: str) -> list[str]:
    return UPSTREAM.get(probe_id.upper(), [])


def issue_url(ref: str) -> str:
    return f"https://github.com/openminion/openminion/issues/{ref.lstrip('#')}"
