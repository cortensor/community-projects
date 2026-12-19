import json
from datetime import date

import pytest

from triage_minion.policy import (
    APPROVAL_THRESHOLD_KRW,
    Ticket,
    classify_category,
    classify_urgency,
    decide,
    missing_fields,
    parse_amount,
)


def T(tid="T-1", subject="", body="", received="2026-12-14", requester="팀"):
    return Ticket(id=tid, subject=subject, body=body, received=received, requester=requester)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("비품 구매 요청 견적 발주", "purchase"),
        ("3층 탕비실 누수 보수 요청", "facility"),
        ("유지보수 계약 갱신 검토 NDA", "contract"),
        ("출장 경비 정산 증빙 제출", "expense"),
        ("이사회 보고용 현황 요약 자료", "report"),
        ("점심 메뉴 추천 부탁드립니다", "other"),
    ],
)
def test_category(text, expected):
    assert classify_category(text)[0] == expected


def test_amount_parsing():
    assert parse_amount("예산 240만원") == 2_400_000
    assert parse_amount("금액 87만원") == 870_000
    assert parse_amount("계약 금액은 4,800만원") == 48_000_000
    assert parse_amount("금액 350,000원") == 350_000
    assert parse_amount("금액 미정") is None


def test_urgency_keywords_and_age():
    assert classify_urgency("(긴급) 누수", "2026-12-14") == "high"
    assert classify_urgency("참고 부탁드립니다", "2026-12-14") == "low"
    assert classify_urgency("일반 요청", "2026-12-11", today=date(2026, 12, 14)) == "high"
    assert classify_urgency("일반 요청", "2026-12-14", today=date(2026, 12, 14)) == "normal"


def test_missing_fields_detects_values_not_words():
    body = "4층 회의실 의자 12개 예산 240만원 납기 12/22 품목 사무용 의자"
    assert missing_fields("purchase", body) == []
    assert "수량" in missing_fields("purchase", "의자 교체 부탁드립니다")
    assert missing_fields("facility", "3층 탕비실에서 물이 새고 있습니다") == []


def test_decide_routes_and_due():
    d = decide(T(body="3층 탕비실 누수 보수 요청"), today=date(2026, 12, 14))
    assert d.category == "facility"
    assert d.owner == "시설팀"
    assert d.urgency == "high"
    assert d.due_iso == "2026-12-14"


def test_contract_always_needs_human():
    d = decide(T(body="A사 NDA 검토 요청, 상대방 B테크, 기한 12/20"))
    assert d.category == "contract"
    assert d.risk == "high"
    assert d.needs_human is True


def test_large_purchase_escalates():
    small = decide(T(body="프린터 토너 5개 구매 예산 35만원 품목 토너 납기 12/20"))
    big = decide(T(body="노트북 20대 구매 예산 400만원 품목 노트북 납기 12/20"))
    assert small.needs_human is False
    assert big.amount_krw == 4_000_000 > APPROVAL_THRESHOLD_KRW
    assert big.needs_human is True
