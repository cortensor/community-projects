"""The schedule of a benchmark run: when each job is submitted and when each fault strikes.

Built from a seed alone, so every arm of a run meets exactly the same jobs and faults at
the same simulated times. All times are seconds on the simulated clock from the run's start.

Faults:
    kill_worker     SIGKILL the worker process; start it again after `duration`
    kill_sender     the same for the sender
    suspend_worker  SIGSTOP the worker for `duration` (a closed laptop)
    partition       cut the link for `duration`; mode drop, stall, or mute (replies lost)
    bystander       run OpenMinion's read-only `a2actl agents list` on the worker's A2A store

Jobs: `normal` jobs come from submitter "a". A `duplicate` is the same key and input sent
again later, once, by "a2": a second outbox of the same sender that has no record of the
first submission. A `conflicting` job is the same key with other input from another sender, "b".
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import asdict, dataclass

from outlast.hashing import canonical_json

FAULT_KINDS = ("kill_worker", "kill_sender", "suspend_worker", "partition", "bystander")
PARTITION_MODES = ("drop", "stall", "mute")


@dataclass(frozen=True)
class Fault:
    at: float
    kind: str
    duration: float = 0.0
    mode: str = ""


@dataclass(frozen=True)
class JobSpec:
    at: float
    business_key: str
    input: dict
    kind: str        # normal | duplicate | conflicting
    submitter: str   # a | a2 | b


@dataclass(frozen=True)
class FaultRates:
    """Faults per simulated hour, and how long each lasts (seconds, lowest to highest)."""

    kill_worker: float = 0.25
    kill_sender: float = 0.25
    suspend_worker: float = 0.25
    partition: float = 0.5
    bystander: float = 0.5
    down: tuple[float, float] = (60.0, 900.0)
    frozen: tuple[float, float] = (30.0, 600.0)
    cut: tuple[float, float] = (60.0, 1800.0)
    duplicate_share: float = 0.05
    conflicting_share: float = 0.05


@dataclass(frozen=True)
class Schedule:
    seed: int
    duration: float
    events: tuple[Fault, ...]
    jobs: tuple[JobSpec, ...]

    def to_json(self) -> dict:
        return {"seed": self.seed, "duration": self.duration,
                "events": [asdict(e) for e in self.events], "jobs": [asdict(j) for j in self.jobs]}

    @staticmethod
    def from_json(data: dict) -> Schedule:
        return Schedule(data["seed"], data["duration"],
                        tuple(Fault(**e) for e in data["events"]), tuple(JobSpec(**j) for j in data["jobs"]))

    def digest(self) -> str:
        return hashlib.sha256(canonical_json(self.to_json()).encode()).hexdigest()


def build_schedule(seed: int, *, jobs: int, duration: float, rates: FaultRates | None = None) -> Schedule:
    rates = rates or FaultRates()
    rng = random.Random(f"schedule:{seed}")
    hours = duration / 3600.0
    lasting = {"kill_worker": rates.down, "kill_sender": rates.down, "suspend_worker": rates.frozen,
               "partition": rates.cut, "bystander": (0.0, 0.0)}
    events = []
    for kind in FAULT_KINDS:
        for _ in range(max(1, round(getattr(rates, kind) * hours))):
            length = rng.uniform(*lasting[kind])
            mode = rng.choice(PARTITION_MODES) if kind == "partition" else ""
            events.append(Fault(round(rng.uniform(0.0, duration - length), 3), kind, round(length, 3), mode))
    events.sort(key=lambda fault: (fault.at, fault.kind))

    arrivals = sorted(rng.uniform(0.0, duration * 0.9) for _ in range(jobs))
    normal = [
        JobSpec(round(at, 3), f"s{seed}-j{index:05d}", {"report": index, "text": f"report {index} of seed {seed}"},
                "normal", "a")
        for index, at in enumerate(arrivals)
    ]
    extras = []
    picked = rng.sample(normal, round(jobs * (rates.duplicate_share + rates.conflicting_share)))
    duplicates = round(jobs * rates.duplicate_share)
    for position, first in enumerate(picked):
        later = round(min(duration, first.at + rng.uniform(1.0, 3600.0)), 3)
        if position < duplicates:
            extras.append(JobSpec(later, first.business_key, first.input, "duplicate", "a2"))
        else:
            edited = {**first.input, "text": first.input["text"] + " (edited)"}
            extras.append(JobSpec(later, first.business_key, edited, "conflicting", "b"))
    return Schedule(seed, duration, tuple(events),
                    tuple(sorted(normal + extras, key=lambda job: (job.at, job.business_key, job.submitter))))
