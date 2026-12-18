"""Typed domain and agent-response models."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class PurchaseInvoice(BaseModel):
    row_id: int
    supplier_name: str
    supplier_gstin: str
    invoice_number: str
    invoice_date: date
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal
    total: Decimal
    source_line: int = 0

    @property
    def tax_total(self) -> Decimal:
        return self.igst + self.cgst + self.sgst + self.cess


class Gstr2bInvoice(BaseModel):
    id: str
    supplier_name: str
    supplier_gstin: str
    invoice_number: str
    invoice_date: date
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal
    total: Decimal
    place_of_supply: str = ""
    itc_eligible: bool = True
    ineligibility_reason: str = ""
    reverse_charge: bool = False

    @property
    def tax_total(self) -> Decimal:
        return self.igst + self.cgst + self.sgst + self.cess


class AliasRule(BaseModel):
    gstin: str
    book_invoice: str
    portal_invoice: str
    reason: str
    source: str = ""


class Candidate(BaseModel):
    g2b_id: str
    portal_invoice: str
    portal_name: str
    same_number: bool
    same_date: bool
    alias_used: bool
    delta_taxable: Decimal
    delta_tax: Decimal
    itc_eligible: bool
    reasons: list[str] = Field(default_factory=list)


class ExceptionRow(BaseModel):
    row_id: int
    kind: str
    book_invoice: str
    supplier_name: str
    supplier_gstin: str
    invoice_date: date
    taxable_value: Decimal
    tax_total: Decimal
    total: Decimal
    candidates: list[Candidate] = Field(default_factory=list)
    note: str = ""


class MatchRecord(BaseModel):
    row_id: int | None
    g2b_id: str
    tier: Literal["EXACT", "REVIEWED"]
    book_invoice: str
    portal_invoice: str
    supplier_name: str
    taxable_value: Decimal
    tax_total: Decimal
    reason: str


class Reconciliation(BaseModel):
    register_invoice_count: int
    gstr2b_invoice_count: int
    exact_matches: list[MatchRecord]
    exceptions: list[ExceptionRow]
    portal_only: list[Gstr2bInvoice]
    register_itc_total: Decimal
    gstr2b_eligible_itc_total: Decimal
    gstr2b_ineligible_itc_total: Decimal
    exact_itc: Decimal
    remaining_exception_itc: Decimal
    tolerance_paise: int

    @property
    def exact_count(self) -> int:
        return len(self.exact_matches)

    @property
    def exception_count(self) -> int:
        return len(self.exceptions)

    @property
    def portal_only_count(self) -> int:
        return len(self.portal_only)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="ignore")

    row_id: int
    decision: Literal["MATCH", "ESCALATE"]
    portal_invoice: str = ""
    reason: str = ""

    @field_validator("decision", mode="before")
    @classmethod
    def _normalise_decision(cls, value):
        return str(value or "").strip().upper()

    @model_validator(mode="before")
    @classmethod
    def _accept_model_invoice_alias(cls, data):
        if not isinstance(data, dict):
            return data
        if not data.get("portal_invoice"):
            for key in ("choice", "candidate", "candidate_invoice", "invoice"):
                if data.get(key):
                    data = {**data, "portal_invoice": str(data[key]).strip()}
                    break
        return data


class ProposalBatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    proposals: list[Proposal]


class ValidatedProposal(BaseModel):
    row_id: int
    decision: Literal["MATCH", "ESCALATE"]
    portal_invoice: str = ""
    reason: str
    accepted: bool
    validation: str


class ReviewResult(BaseModel):
    proposals: list[Proposal]
    validated: list[ValidatedProposal]
    accepted: list[ValidatedProposal]
    rejected: list[ValidatedProposal]
    missing_row_ids: list[int]
    duplicate_row_ids: list[int]


class ClaimSummary(BaseModel):
    exact_itc: Decimal
    reviewed_itc: Decimal
    claimed_itc: Decimal
    eligible_itc: Decimal
    blocked_itc: Decimal
    reconciled: bool
    reason: str = ""
