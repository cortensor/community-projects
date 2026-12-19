"""Deterministic triage policy for an office-operations inbox.

The model writes prose; this module decides. Keeping the decision rules in pure
Python is what makes the agent auditable and testable - the same rule set is
what a reviewer reruns to check our triage output.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Iterable

CATEGORIES = ("purchase", "facility", "contract", "expense", "report", "other")

KEYWORDS: dict[str, tuple[str, ...]] = {
    "purchase": ("구매", "발주", "견적", "단가", "납기", "입고", "물품", "비품", "소모품", "수량"),
    "facility": ("시설", "누수", "조명", "에어컨", "냉난방", "파손", "보수", "전기", "출입", "주차"),
    "contract": ("계약", "협약", "갱신", "해지", "약관", "NDA", "비밀유지", "검토", "법무"),
    "expense": ("정산", "증빙", "세금계산서", "영수증", "출장", "경비", "환급", "지급"),
    "report": ("보고", "자료", "요약", "실적", "현황", "지표", "대시보드", "리포트"),
}

URGENT = ("긴급", "오늘", "즉시", "당일", "내일", "ASAP", "마감임박", "지연")
LOW = ("참고", "여유", "다음달", "차주", "긴급하지")

MONEY = re.compile(r"([0-9][0-9,]*)\s*(만원|원|천원)")
# A field counts as present when its value can be found, not when the word
# "품목" was typed. Each entry is (label, pattern).
DATE_PAT = r"(\d{1,2}\s*/\s*\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일|\d{4}-\d{2}-\d{2})"
FIELD_PATTERNS: dict[str, tuple[tuple[str, str], ...]] = {
    "purchase": (
        ("품목", r"(품목|물품|비품|소모품|의자|토너|프린터|모니터|책상|장비|랙|케이블)"),
        ("수량", r"(\d+\s*(개|EA|ea|대|박스|세트|장|권|롤))"),
        ("예산", r"([0-9][0-9,]*\s*(만원|원|천원)|예산)"),
        ("납기", DATE_PAT + r"|납기"),
    ),
    "facility": (
        ("위치", r"(\d+\s*층|[가-힣]+관|동편|서편|탕비실|회의실|주차장|화장실)"),
        ("증상", r"(누수|물이\s*새|파손|고장|작동|불이|깨|막혀|소음|냄새)"),
    ),
    "contract": (
        ("상대방", r"(상대방|협력사|[A-Z]사|㈜|[가-힣]{2,}테크|[가-힣]{2,}상사)"),
        ("기한", DATE_PAT + r"|만료|기한"),
    ),
    "expense": (
        ("금액", r"([0-9][0-9,]*\s*(만원|원|천원))"),
        ("증빙", r"(증빙|영수증|세금계산서|카드|정산서)"),
    ),
    "report": (
        ("대상", r"(대상|이사회|보고용|운영\s*전반|실적|현황)"),
        ("기한", DATE_PAT + r"|기한"),
    ),
    "other": (),
}

# 전결 기준: 300만 원 초과 구매는 팀장 승인 대상
APPROVAL_THRESHOLD_KRW = 3_000_000


@dataclass
class Ticket:
    id: str
    subject: str
    body: str
    received: str  # ISO date
    requester: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def text(self) -> str:
        return f"{self.subject}\n{self.body}"


@dataclass
class Decision:
    ticket_id: str
    category: str
    urgency: str
    score: int
    amount_krw: int | None
    missing_fields: list[str]
    owner: str
    due_iso: str
    risk: str
    needs_human: bool
    reason: str

    def as_dict(self) -> dict:
        return {
            "ticket_id": self.ticket_id,
            "category": self.category,
            "urgency": self.urgency,
            "score": self.score,
            "amount_krw": self.amount_krw,
            "missing_fields": self.missing_fields,
            "owner": self.owner,
            "due_iso": self.due_iso,
            "risk": self.risk,
            "needs_human": self.needs_human,
            "reason": self.reason,
        }


OWNER = {
    "purchase": "구매팀",
    "facility": "시설팀",
    "contract": "법무팀",
    "expense": "재무팀",
    "report": "운영기획",
    "other": "총무팀",
}


def _hits(text: str, words: Iterable[str]) -> list[str]:
    flat = text.replace(" ", "")
    return [w for w in words if w.replace(" ", "") in flat]


def parse_amount(text: str) -> int | None:
    best: int | None = None
    for raw, unit in MONEY.findall(text):
        value = int(raw.replace(",", ""))
        if unit == "만원":
            value *= 10_000
        elif unit == "천원":
            value *= 1_000
        best = value if best is None else max(best, value)
    return best


def classify_category(text: str) -> tuple[str, str]:
    scores = {cat: len(_hits(text, words)) for cat, words in KEYWORDS.items()}
    best = max(scores.items(), key=lambda kv: (kv[1], -CATEGORIES.index(kv[0])))
    if best[1] == 0:
        return "other", "no category keyword matched"
    return best[0], f"{best[0]} keywords: {best[1]}"


def classify_urgency(text: str, received: str, today: date | None = None) -> str:
    if _hits(text, URGENT):
        return "high"
    if _hits(text, LOW):
        return "low"
    today = today or date.today()
    try:
        age = (today - datetime.fromisoformat(received).date()).days
    except ValueError:
        return "normal"
    return "high" if age >= 2 else "normal"


def missing_fields(category: str, text: str) -> list[str]:
    flat = text.replace(" ", "")
    missing = []
    for label, pattern in FIELD_PATTERNS[category]:
        if not re.search(pattern, text) and not re.search(pattern, flat):
            missing.append(label)
    return missing


def decide(ticket: Ticket, today: date | None = None) -> Decision:
    text = ticket.text
    category, why = classify_category(text)
    urgency = classify_urgency(text, ticket.received, today)
    # a facility defect that can hurt someone or stop work is high even without
    # the word "긴급": leaks, damage, live electrics, flooding.
    if category == "facility" and _hits(text, ("누수", "파손", "고장", "불이", "감전", "침수", "물이새")):
        urgency = "high"
    amount = parse_amount(text)
    missing = missing_fields(category, text)
    today = today or date.today()

    score = 0
    score += {"high": 45, "normal": 30, "low": 10}[urgency]
    score += min(len(missing) * 8, 24)
    score += 20 if category in ("contract", "facility") else 0
    if amount:
        score += min(amount // 500_000, 20)

    risk = "low"
    if category == "contract":
        risk = "high"
    elif amount and amount > APPROVAL_THRESHOLD_KRW:
        risk = "high"
    elif urgency == "high":
        risk = "medium"

    needs_human = risk == "high" or score >= 70
    base_days = 0 if urgency == "high" else (3 if urgency == "normal" else 7)
    if category in ("facility", "contract"):
        base_days = max(base_days - 1, 0)
    due = date.fromordinal(today.toordinal() + base_days).isoformat()

    reason = (
        f"{why}; urgency={urgency}; missing={','.join(missing) or 'none'}; "
        f"amount={amount if amount else 'n/a'}; risk={risk}"
    )
    return Decision(
        ticket_id=ticket.id,
        category=category,
        urgency=urgency,
        score=min(score, 100),
        amount_krw=amount,
        missing_fields=missing,
        owner=OWNER[category],
        due_iso=due,
        risk=risk,
        needs_human=needs_human,
        reason=reason,
    )
