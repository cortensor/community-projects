"""Search a release history for where a bug starts and stops.

Each release gets one of three verdicts: bug, ok, or can't run. A release that
can't run the test tells us nothing, so the search steps around it instead of
treating it as an answer. The search assumes the bug appears once and, if
fixed, is fixed once (a single window of bad releases); the result says so
when it sees evidence against that.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .pypi import Release
from .verdict import Status, Verdict

Check = Callable[[Release], Verdict]
OnResult = Callable[[int, Verdict], None]


@dataclass
class Boundary:
    """The change between two adjacent tested releases."""

    before: str  # last release with the old behaviour
    after: str  # first release with the new behaviour
    untestable_between: list[str] = field(default_factory=list)

    @property
    def exact(self) -> bool:
        return not self.untestable_between


@dataclass
class Result:
    package: str
    releases: list[str]
    verdicts: dict[str, Verdict]
    latest: Verdict | None = None
    broke: Boundary | None = None  # ok -> bug
    fixed: Boundary | None = None  # bug -> ok
    bug_found: bool = False
    present_since_oldest: str | None = None  # bug already in the oldest runnable release
    notes: list[str] = field(default_factory=list)
    needs_ok: bool = False  # a model wrote the test: believe it only if it can also pass

    @property
    def unconfirmed(self) -> bool:
        """The bug showed, but the test never passed, so it may just always fail."""
        passed = any(v.status is Status.OK for v in self.verdicts.values())
        return self.needs_ok and self.bug_found and not passed

    @property
    def still_broken(self) -> bool | None:
        if self.latest is None or self.unconfirmed:
            return None
        if self.latest.status is Status.BUG and self.latest.version != self.releases[-1]:
            return None  # newer releases couldn't run the test, so nobody knows
        return self.latest.status is Status.BUG

    @property
    def tested(self) -> int:
        return len(self.verdicts)

    @property
    def broke_in(self) -> str | None:
        return self.broke.after if self.broke else None

    @property
    def fixed_in(self) -> str | None:
        return self.fixed.after if self.fixed else None

    def affected_specifier(self) -> str | None:
        if not self.bug_found or self.unconfirmed:
            return None
        lower = self.broke_in or self.present_since_oldest
        parts = []
        if lower:
            parts.append(f">={lower}")
        if self.fixed_in:
            parts.append(f"<{self.fixed_in}")
        return ",".join(parts) or None

    def pin_advice(self) -> str:
        if not self.bug_found:
            return "No release showed the bug."
        if self.unconfirmed:
            return "None: the test never passed, so this result is unconfirmed."
        if self.still_broken is False and self.fixed_in:
            return f"Upgrade to {self.fixed_in} or later."
        if self.still_broken is False:
            return f"Upgrade to {self.latest.version} (the exact fix release wasn't found)."
        if self.broke:
            return f"Pin below {self.broke.after} (last good: {self.broke.before})."
        return "No good release found in the tested range."


class Searcher:
    def __init__(
        self,
        package: str,
        releases: list[Release],
        check: Check,
        on_result: OnResult | None = None,
        max_checks: int = 40,
    ) -> None:
        self.package = package
        self.releases = releases
        self.check = check
        self.on_result = on_result
        self.max_checks = max_checks
        self.verdicts: dict[int, Verdict] = {}
        self.notes: list[str] = []

    # -- probing ---------------------------------------------------------
    def status(self, i: int) -> Status:
        if i not in self.verdicts:
            if len(self.verdicts) >= self.max_checks:
                raise _Budget()
            verdict = self.check(self.releases[i])
            self.verdicts[i] = verdict
            if self.on_result:
                self.on_result(i, verdict)
        return self.verdicts[i].status

    def first_runnable(self, indices: range | list[int]) -> int | None:
        for i in indices:
            if self.status(i) is not Status.CANT_RUN:
                return i
        return None

    def boundary(self, lo: int, hi: int) -> Boundary:
        """lo and hi have different known verdicts; narrow the change down."""
        lo_status = self.status(lo)
        while hi - lo > 1:
            mid = (lo + hi) // 2
            order = [mid]
            for step in range(1, hi - lo):
                order += [mid + step, mid - step]
            probe = None
            for j in order:
                if lo < j < hi and self.status(j) is not Status.CANT_RUN:
                    probe = j
                    break
            if probe is None:
                break  # everything between can't run
            if self.status(probe) is lo_status:
                lo = probe
            else:
                hi = probe
        between = [self.releases[j].version for j in range(lo + 1, hi)]
        return Boundary(self.releases[lo].version, self.releases[hi].version, between)

    # -- the search ------------------------------------------------------
    def run(self, known_bad: str | None = None) -> Result:
        versions = [r.version for r in self.releases]
        result = Result(self.package, versions, {})
        n = len(self.releases)
        if n == 0:
            result.notes.append("No releases to test.")
            return result
        try:
            self._search(result, known_bad)
        except _Budget:
            result.notes.append(f"Stopped after {self.max_checks} checks (the limit).")
        if any(v.status is Status.BUG for v in self.verdicts.values()):
            result.bug_found = True  # also when the search stopped before using it
        result.verdicts = {self.releases[i].version: v for i, v in sorted(self.verdicts.items())}
        result.notes.extend(self.notes)
        return result

    def _search(self, result: Result, known_bad: str | None) -> None:
        n = len(self.releases)
        latest = self.first_runnable(range(n - 1, -1, -1))
        if latest is None:
            result.notes.append("The test couldn't run on any release.")
            return
        result.latest = self.verdicts[latest]

        bug_at = latest if self.status(latest) is Status.BUG else None
        if bug_at is None and known_bad:
            idx = next((i for i, r in enumerate(self.releases) if r.version == known_bad), None)
            if idx is None:
                self.notes.append(f"{known_bad} is not in the tested range.")
            elif self.status(idx) is Status.BUG:
                bug_at = idx
            else:
                self.notes.append(
                    f"The bug did not reproduce on {known_bad}, the version it was reported on"
                    f" ({self.verdicts[idx].reason})."
                )
        oldest = self.first_runnable(range(0, latest + 1))
        if bug_at is None and oldest is not None and self.status(oldest) is Status.BUG:
            bug_at = oldest
        if bug_at is None:
            # Coarse scan for a window of bad releases in the middle.
            span = latest - (oldest or 0)
            for k in range(1, 7):
                i = (oldest or 0) + span * k // 7
                if self.status(i) is Status.BUG:
                    bug_at = i
                    break
        if bug_at is None:
            return
        result.bug_found = True

        # Where did it start?
        if oldest is not None and oldest < bug_at:
            if self.status(oldest) is Status.BUG:
                result.present_since_oldest = self.releases[oldest].version
            else:
                result.broke = self.boundary(oldest, bug_at)
        else:
            result.present_since_oldest = self.releases[bug_at].version
        if result.present_since_oldest and oldest and oldest > 0:
            skipped = [self.releases[j].version for j in range(0, oldest)]
            self.notes.append(f"Older releases couldn't run the test: {_span(skipped)}.")

        # Where did it stop?
        if self.status(latest) is Status.OK:
            result.fixed = self.boundary(bug_at, latest)


class _Budget(Exception):
    pass


def _span(versions: list[str]) -> str:
    if not versions:
        return ""
    if len(versions) == 1:
        return versions[0]
    return f"{versions[0]} to {versions[-1]}"


def search(
    package: str,
    releases: list[Release],
    check: Check,
    *,
    known_bad: str | None = None,
    on_result: OnResult | None = None,
    max_checks: int = 40,
) -> Result:
    return Searcher(package, releases, check, on_result, max_checks).run(known_bad)


def as_yes_no(check: Check) -> Check:
    """The usual bisect oracle: any failure counts as the bug.

    Used to show what a yes/no bisect concludes from the same runs.
    """

    def wrapped(release: Release) -> Verdict:
        verdict = check(release)
        if verdict.status is Status.CANT_RUN:
            return Verdict(
                verdict.version,
                Status.BUG,
                f"(counted as bug) {verdict.reason}",
                verdict.seconds,
                verdict.exit_code,
                verdict.output_tail,
                True,
            )
        return verdict

    return wrapped
