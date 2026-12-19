"""Optional public GitHub timeline check. No model or token required."""

from datetime import datetime, timezone
import re

import httpx
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, model_validator
from typing import Literal


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    number: int = Field(gt=0)
    state: Literal["open", "closed", "merged"]
    draft: bool | None = None


def reference_status(ref):
    if ref["state"] == "open" and ref.get("draft") is True:
        return "open draft"
    return ref["state"]


class Timeline(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repo: str = Field(pattern=r"^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$")
    issue: int = Field(gt=0, strict=True)
    checked_at: AwareDatetime
    pages: int = Field(ge=1, le=5)
    external_pr_count: int = Field(ge=0)
    references: list[Reference]

    @model_validator(mode="after")
    def distinct(self):
        numbers = {ref.number for ref in self.references}
        if len(numbers) != len(self.references):
            raise ValueError("Duplicate PR reference")
        return self


def fetch_timeline(repo, number):
    """Count distinct PRs. Preserve external mentions separately from local work."""
    if (
        not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo)
        or type(number) is not int
        or number < 1
    ):
        raise ValueError("Invalid issue identity")
    local = {}
    external = set()
    with httpx.Client(
        timeout=12, headers={"User-Agent": "cortensor-bounty-triage-agent"}
    ) as client:
        for page in range(1, 6):
            result = client.get(
                f"https://api.github.com/repos/{repo}/issues/{number}/timeline",
                params={"per_page": 100, "page": page},
            )
            result.raise_for_status()
            events = result.json()
            if not isinstance(events, list):
                raise ValueError("Expected timeline events")
            for event in events:
                if event.get("event") != "cross-referenced":
                    continue
                issue = (event.get("source") or {}).get("issue") or {}
                pr = issue.get("pull_request")
                if pr is None:
                    continue
                match = re.fullmatch(
                    r"https://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)/pull/([1-9]\d*)",
                    issue.get("html_url", ""),
                )
                if not match or not isinstance(pr, dict):
                    raise ValueError("Incomplete PR reference")
                owner_repo, raw = match.groups()
                if owner_repo.casefold() != repo.casefold():
                    external.add((owner_repo.casefold(), int(raw)))
                    continue
                state = "merged" if pr.get("merged_at") else issue.get("state")
                ref = Reference(
                    number=int(raw), state=state,
                    draft=issue.get("draft") if state == "open" else None,
                )
                if ref.number in local and local[ref.number] != ref:
                    raise ValueError("PR state changed during pagination")
                local[ref.number] = ref
            if "next" not in result.links:
                break
        else:
            raise ValueError("Incomplete timeline after five pages")
    return Timeline(
        repo=repo,
        issue=number,
        checked_at=datetime.now(timezone.utc),
        pages=page,
        external_pr_count=len(external),
        references=sorted(local.values(), key=lambda r: r.number),
    ).model_dump(mode="json", exclude_none=True)


def apply_timeline(row, payload):
    evidence = Timeline.model_validate(payload)
    if (row["repo"].casefold(), row["number"]) != (
        evidence.repo.casefold(),
        evidence.issue,
    ):
        raise ValueError("Timeline is for a different issue")
    if evidence.checked_at < datetime.fromisoformat(row["captured"]):
        raise ValueError("Timeline predates issue snapshot")
    updated = {**row, "timeline": evidence.model_dump(mode="json", exclude_none=True)}
    if row["action"] == "Investigate" and any(
        ref.state in ("open", "merged") for ref in evidence.references
    ):
        updated.update(
            action="Coordinate",
            reason="Check the referenced PR for overlap before starting. A mention alone cannot establish ownership.",
        )
    return updated
