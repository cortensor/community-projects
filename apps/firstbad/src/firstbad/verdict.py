"""The three verdicts and how a test run is turned into one."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from enum import StrEnum


class Status(StrEnum):
    BUG = "bug"
    OK = "ok"
    CANT_RUN = "cant_run"


@dataclass
class Verdict:
    version: str
    status: Status
    reason: str
    seconds: float = 0.0
    exit_code: int | None = None
    output_tail: str = ""
    cached: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["status"] = str(self.status)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> Verdict:
        data = dict(data)
        data["status"] = Status(data["status"])
        return cls(**data)


# The last "SomeError: message" line of a traceback.
_EXC_LINE = re.compile(
    r"^(?P<name>[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Failure|Warning))(?::\s?(?P<msg>.*))?$"
)


def last_exception(stderr: str) -> tuple[str, str] | None:
    """Return (exception name, message) of the last traceback in stderr, if any."""
    if "Traceback (most recent call last)" not in stderr:
        return None
    for line in reversed(stderr.strip().splitlines()):
        match = _EXC_LINE.match(line.strip())
        if match:
            return match.group("name"), (match.group("msg") or "").strip()
    return None


def classify(
    version: str,
    exit_code: int,
    stdout: str,
    stderr: str,
    *,
    symptom: str | None = None,
    seconds: float = 0.0,
) -> Verdict:
    """Turn one test run into a verdict.

    The test protocol: exit 0 when the behaviour is correct; fail with an
    AssertionError when the bug is present. Anything else means the test could
    not run on this release (an import error, a changed API, a crash), and is
    never counted as either answer.
    """
    output = (stdout + "\n" + stderr).strip()
    tail = "\n".join(output.splitlines()[-12:])
    if exit_code == 0:
        return Verdict(version, Status.OK, "test passed", seconds, exit_code, tail)
    exc = last_exception(stderr)
    if exc is None:
        return Verdict(
            version,
            Status.CANT_RUN,
            f"exited with code {exit_code} without a traceback",
            seconds,
            exit_code,
            tail,
        )
    name, message = exc
    short = f"{name}: {message}"[:240] if message else name
    if name.rsplit(".", 1)[-1] == "AssertionError":
        if symptom and symptom.lower() not in output.lower():
            return Verdict(
                version,
                Status.CANT_RUN,
                f"failed, but not with the reported symptom ({short})",
                seconds,
                exit_code,
                tail,
            )
        return Verdict(version, Status.BUG, short, seconds, exit_code, tail)
    return Verdict(version, Status.CANT_RUN, short, seconds, exit_code, tail)
