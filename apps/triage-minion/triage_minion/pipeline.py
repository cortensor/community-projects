"""The workflow: read -> classify -> ground -> draft -> (approval) -> queue.

Two engines share one tool set:
  * `deterministic` - the rule engine drives the tools. Fast, offline, auditable.
  * `agent`         - an OpenMinion Agent drives the same tools with a model.
Either way every side effect goes through `queue_reply`, which the runtime marks
dangerous, so a person has to approve it.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from openminion import Agent

from . import tools
from .policy import Decision, Ticket, decide
from .store import Store

INSTRUCTIONS = """당신은 전자·IT 제조사 총무/구매 요청 분류 담당입니다.
규칙은 classify_ticket 도구가 결정합니다. 당신은 규칙을 새로 만들지 않습니다.
답장 초안은 3문장 이내로, 요청자가 다음에 할 일을 분명히 적습니다.
송신에 해당하는 queue_reply는 사람 승인 없이 호출하지 않습니다."""


@dataclass
class RunRecord:
    ticket_id: str
    decision: Decision
    draft: str
    queued: bool
    approval: str = ""
    registry: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            **self.decision.as_dict(),
            "draft_chars": len(self.draft),
            "queued": self.queued,
            "approval": self.approval,
            "registry_found": bool(self.registry.get("found")),
        }


class TriageMinion:
    def __init__(self, store: Store, session_id: str = "triage-minion-1"):
        self.store = store
        self.session_id = session_id
        tools.bind(store)
        self.timings: dict[str, float] = {}

    # ----------------------------------------------------------- classify
    def triage(self, limit: int = 10) -> list[Decision]:
        t0 = time.perf_counter()
        listed = tools.list_tickets(limit)
        self.timings["list_tickets_ms"] = (time.perf_counter() - t0) * 1000
        ids = [line.split("|")[0] for line in listed.splitlines() if line.strip()]
        out: list[Decision] = []
        t1 = time.perf_counter()
        for tid in ids:
            raw = tools.classify_ticket(tid)
            out.append(decide_from_json(raw))
        self.timings["classify_ms"] = (time.perf_counter() - t1) * 1000
        return out

    # ------------------------------------------------------------ drafting
    def compose_reply(self, ticket: Ticket, d: Decision) -> str:
        """Deterministic composer - the fallback when no model is configured."""
        head = {
            "purchase": "요청하신 구매 건은 구매팀으로 넘겼습니다.",
            "facility": "시설 요청을 접수했습니다. 시설팀이 확인 후 연락드립니다.",
            "contract": "계약 검토 요청을 법무팀에 전달했습니다.",
            "expense": "정산 요청을 재무팀에 전달했습니다.",
            "report": "자료 요청을 운영기획에 전달했습니다.",
            "other": "요청을 접수해 담당 부서에 전달했습니다.",
        }[d.category]
        parts = [f"{ticket.requester or '요청자'}님, {head}"]
        if d.missing_fields:
            parts.append("빠진 항목이 있어 먼저 확인이 필요합니다: " + ", ".join(d.missing_fields) + ".")
        else:
            parts.append("필요 서류는 모두 확인했습니다.")
        parts.append(f"처리 기한은 {d.due_iso}이며, 담당은 {d.owner}입니다.")
        return " ".join(parts)

    # ------------------------------------------------------------- approval
    @staticmethod
    def approval_policy(name: str, payload: dict, reason: str) -> bool:
        """The single gate for every side effect.

        Low and medium risk are approved; high risk (contract work, purchases over the
        approval threshold) is always refused and left for a person.
        """
        risk = str(payload.get("risk", "medium"))
        approved = risk != "high"
        who = payload.get("ticket_id", "")
        print(f"  [approval] {name} {who} risk={risk} -> "
              f"{'APPROVED' if approved else 'REFUSED'} ({reason[:90]})")
        return approved

    # ---------------------------------------------------------------- run
    def run(self, limit: int = 10, approve_high: bool = False, agent_digest: bool = True) -> dict:
        started = time.time()
        decisions = self.triage(limit)
        records: list[RunRecord] = []
        for d in decisions:
            ticket = self.store.get_ticket(d.ticket_id)
            assert ticket is not None
            draft = self.compose_reply(ticket, d)
            tools.save_draft(d.ticket_id, draft)
            approved = approve_high or self.approval_policy(
                "queue_reply", {"ticket_id": d.ticket_id, "risk": d.risk}, d.reason
            )
            approval = "approved" if approved else "needs_human"
            if approved:
                tools.queue_reply(d.ticket_id, draft)
            records.append(
                RunRecord(d.ticket_id, d, draft, queued=approved, approval=approval)
            )
            self.store.log({"event": "triaged", **records[-1].as_dict()})

        digest = self.digest(records) if agent_digest else ""
        elapsed = time.time() - started
        return {
            "session_id": self.session_id,
            "engine": "openminion-deterministic-tools",
            "tickets": len(records),
            "queued": sum(1 for r in records if r.queued),
            "needs_human": sum(1 for r in records if not r.queued),
            "elapsed_s": round(elapsed, 3),
            "timings": {k: round(v, 2) for k, v in self.timings.items()},
            "digest": digest,
            "records": [r.as_dict() for r in records],
        }

    # -------------------------------------------------------------- agent
    def digest(self, records: list[RunRecord]) -> str:
        """One Agent turn over the finished triage, using the same tools."""
        brief = "\n".join(
            f"{r.ticket_id} {r.decision.category}/{r.decision.urgency} "
            f"risk={r.decision.risk} owner={r.decision.owner} draft={r.draft[:60]}"
            for r in records
        )
        prompt = (
            "아래는 방금 처리한 요청 목록입니다. 오늘 먼저 볼 3건과 그 이유를 한 문단으로 정리하세요.\n"
            + brief
        )
        with Agent(
            instructions=INSTRUCTIONS,
            tools=tools.ALL_TOOLS,
            session_id=self.session_id,
        ) as agent:
            result = agent.run(prompt, approval_callback=self.approval_policy)
        self.last_run_state = getattr(result, "run_state", None)
        return result.text


def decide_from_json(raw: str) -> Decision:
    data = json.loads(raw)
    return Decision(**data)
