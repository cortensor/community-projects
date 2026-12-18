"""Generate the synthetic 40-invoice fixture from a small, reviewable recipe.

The portal shape mirrors a public Sandbox GSTR-2B sample. Every supplier,
invoice and amount in the output is invented for this repository.
"""

from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from two_b_sieve.gstin import make_gstin

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"


def money(value: Decimal | str | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def taxes_for(taxable: Decimal, state_code: str) -> dict[str, Decimal]:
    taxable = money(taxable)
    if state_code == "27":
        cgst = money(taxable * Decimal("0.09"))
        sgst = cgst
        return {
            "igst": Decimal("0.00"),
            "cgst": cgst,
            "sgst": sgst,
            "cess": Decimal("0.00"),
        }
    return {
        "igst": money(taxable * Decimal("0.18")),
        "cgst": Decimal("0.00"),
        "sgst": Decimal("0.00"),
        "cess": Decimal("0.00"),
    }


def supplier_list() -> list[dict[str, str]]:
    specs = [
        ("Suryodaya Traders", "29", "SURYA1234F", "ST"),
        ("Mansa Electricals", "27", "MANSA2345E", "ME"),
        ("Neelkanth Polymers", "24", "NEELK3456P", "NP"),
        ("Ratan Texfab", "27", "RATAN4567T", "RT"),
        ("Deccan Fasteners", "29", "DECCA5678D", "DF"),
        ("Kalyani Packaging", "27", "KALYA6789K", "KP"),
        ("Ashirwad Steel", "27", "ASHIR7890A", "AS"),
        ("Orbit Office Supplies", "07", "ORBIT8901O", "OO"),
        ("Prakash Chemicals", "24", "PRAKA9012C", "PC"),
        ("Vikas Hardware", "27", "VIKAS1234H", "VH"),
    ]
    return [
        {
            "name": name,
            "state": state,
            "pan": pan,
            "prefix": prefix,
            "gstin": make_gstin(state, pan),
        }
        for name, state, pan, prefix in specs
    ]


def invoice(
    *,
    supplier: dict[str, str],
    number: str,
    day: date,
    taxable: Decimal,
    taxes: dict[str, Decimal] | None = None,
    itc_available: bool = True,
    reason: str = "P",
) -> dict:
    taxes = taxes or taxes_for(taxable, supplier["state"])
    total = money(
        money(taxable)
        + taxes["igst"]
        + taxes["cgst"]
        + taxes["sgst"]
        + taxes["cess"]
    )
    return {
        "supplier": supplier,
        "number": number,
        "date": day,
        "taxable": money(taxable),
        "taxes": {k: money(v) for k, v in taxes.items()},
        "total": total,
        "itc_available": itc_available,
        "reason": reason,
    }


def build() -> tuple[list[dict], list[dict], list[dict]]:
    suppliers = supplier_list()
    exact_portal: list[dict] = []
    exact_books: list[dict] = []
    for index, supplier in enumerate(suppliers[:8]):
        for item_index in range(4):
            day = date(2026, 10, 2) + timedelta(days=(index * 3 + item_index) % 12)
            number = f"{supplier['prefix']}/26-27/{1001 + index * 100 + item_index}"
            taxable = money(10000 + index * 2000 + item_index * 1500)
            entry = invoice(
                supplier=supplier,
                number=number,
                day=day,
                taxable=taxable,
            )
            exact_portal.append(entry)
            exact_books.append(dict(entry))

    suryodaya, mansa, neelkanth, ratan, deccan, kalyani, ashirwad, orbit, prakash, vikas = suppliers

    alias_1 = invoice(
        supplier=suryodaya,
        number="INV/26-27/1015",
        day=date(2026, 10, 12),
        taxable=Decimal("171027.78"),
        taxes={
            "igst": Decimal("30785.00"),
            "cgst": Decimal("0.00"),
            "sgst": Decimal("0.00"),
            "cess": Decimal("0.00"),
        },
    )
    alias_2 = invoice(
        supplier=suryodaya,
        number="INV/26-27/1021",
        day=date(2026, 10, 23),
        taxable=Decimal("30000.00"),
        taxes={
            "igst": Decimal("5400.00"),
            "cgst": Decimal("0.00"),
            "sgst": Decimal("0.00"),
            "cess": Decimal("0.00"),
        },
    )
    round_1 = invoice(
        supplier=mansa,
        number="ME/26-27/204",
        day=date(2026, 10, 5),
        taxable=Decimal("40000.00"),
        taxes={
            "igst": Decimal("0.00"),
            "cgst": Decimal("3600.00"),
            "sgst": Decimal("3600.00"),
            "cess": Decimal("0.00"),
        },
    )
    round_2 = invoice(
        supplier=neelkanth,
        number="NP/26-27/309",
        day=date(2026, 10, 18),
        taxable=Decimal("55000.00"),
        taxes={
            "igst": Decimal("9900.00"),
            "cgst": Decimal("0.00"),
            "sgst": Decimal("0.00"),
            "cess": Decimal("0.00"),
        },
    )
    trap = invoice(
        supplier=ratan,
        number="INV/26-27/7771",
        day=date(2026, 10, 9),
        taxable=Decimal("10000.00"),
        taxes={
            "igst": Decimal("0.00"),
            "cgst": Decimal("900.00"),
            "sgst": Decimal("900.00"),
            "cess": Decimal("0.00"),
        },
    )
    portal_only_1 = invoice(
        supplier=ashirwad,
        number="AS/26-27/601",
        day=date(2026, 10, 2),
        taxable=Decimal("9000.00"),
    )
    portal_only_2 = invoice(
        supplier=orbit,
        number="OO/26-27/701",
        day=date(2026, 10, 16),
        taxable=Decimal("14000.00"),
    )
    portal_only_3 = invoice(
        supplier=prakash,
        number="PC/26-27/801",
        day=date(2026, 10, 22),
        taxable=Decimal("11000.00"),
        itc_available=False,
        reason="P",
    )

    portal = [
        *exact_portal,
        alias_1,
        alias_2,
        round_1,
        round_2,
        trap,
        portal_only_1,
        portal_only_2,
        portal_only_3,
    ]

    # Purchase register: the same exact rows, then the eight deliberate exceptions.
    books = list(exact_books)
    alias_1_book = dict(alias_1)
    alias_1_book["number"] = "1015"
    alias_2_book = dict(alias_2)
    alias_2_book["number"] = "1021"
    round_1_book = dict(round_1)
    round_1_book["taxes"] = {
        "igst": Decimal("0.00"),
        "cgst": Decimal("3601.25"),
        "sgst": Decimal("3601.25"),
        "cess": Decimal("0.00"),
    }
    round_1_book["total"] = Decimal("47202.50")
    round_2_book = dict(round_2)
    round_2_book["taxes"] = {
        "igst": Decimal("9903.00"),
        "cgst": Decimal("0.00"),
        "sgst": Decimal("0.00"),
        "cess": Decimal("0.00"),
    }
    round_2_book["total"] = Decimal("64903.00")
    trap_book = dict(trap)
    trap_book["number"] = "INV/26-27/7777"
    missing_2b_1 = invoice(
        supplier=deccan,
        number="DF/26-27/401",
        day=date(2026, 10, 11),
        taxable=Decimal("12000.00"),
    )
    missing_2b_2 = invoice(
        supplier=kalyani,
        number="KP/26-27/512",
        day=date(2026, 10, 20),
        taxable=Decimal("8000.00"),
    )
    invalid_gstin = make_gstin(vikas["state"], vikas["pan"])
    invalid_gstin = invalid_gstin[:-1] + ("0" if invalid_gstin[-1] != "0" else "1")
    invalid_book = invoice(
        supplier={**vikas, "gstin": invalid_gstin},
        number="VH/26-27/001",
        day=date(2026, 10, 14),
        taxable=Decimal("7000.00"),
    )
    books.extend(
        [
            alias_1_book,
            alias_2_book,
            round_1_book,
            round_2_book,
            trap_book,
            missing_2b_1,
            missing_2b_2,
            invalid_book,
        ]
    )
    return portal, books, suppliers


def write_fixtures(portal: list[dict], books: list[dict], suppliers: list[dict]) -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)

    by_supplier: dict[str, dict] = {}
    for entry in portal:
        supplier = entry["supplier"]
        raw = by_supplier.setdefault(
            supplier["gstin"],
            {
                "ctin": supplier["gstin"],
                "trdnm": supplier["name"],
                "supfildt": "14-11-2026",
                "supprd": "102026",
                "inv": [],
            },
        )
        taxes = entry["taxes"]
        raw["inv"].append(
            {
                "inum": entry["number"],
                "typ": "R",
                "txval": float(entry["taxable"]),
                "sgst": float(taxes["sgst"]),
                "cgst": float(taxes["cgst"]),
                "cess": float(taxes["cess"]),
                "igst": float(taxes["igst"]),
                "dt": entry["date"].strftime("%d-%m-%Y"),
                "val": float(entry["total"]),
                "pos": "27",
                "rev": "N",
                "itcavl": "Y" if entry["itc_available"] else "N",
                "rsn": "" if entry["itc_available"] else entry["reason"],
                "diffprcnt": 1,
                "items": [
                    {
                        "num": 1,
                        "txval": float(entry["taxable"]),
                        "rt": 18,
                        "igst": float(taxes["igst"]),
                        "cgst": float(taxes["cgst"]),
                        "sgst": float(taxes["sgst"]),
                        "cess": float(taxes["cess"]),
                    }
                ],
            }
        )

    eligible_itc = sum(
        (entry["total"] - entry["taxable"] for entry in portal if entry["itc_available"]),
        Decimal("0.00"),
    )
    payload = {
        "chksum": "synthetic-fixture-not-a-gst-checksum",
        "data": {
            "gstin": suppliers[0]["gstin"],
            "rtnprd": "102026",
            "version": "1.0",
            "gendt": "14-11-2026",
            "itcsumm": {
                "itcavl": {
                    "nonrevsup": {
                        "b2b": {
                            "igst": float(eligible_itc),
                            "cgst": 0,
                            "sgst": 0,
                            "cess": 0,
                        }
                    }
                }
            },
            "docdata": {"b2b": list(by_supplier.values())},
        },
    }
    (FIXTURES / "gstr2b.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )

    header = [
        "supplier_name",
        "supplier_gstin",
        "invoice_number",
        "invoice_date",
        "irn",
        "place_of_supply",
        "sub_total",
        "gst_rate",
        "cgst",
        "sgst",
        "igst",
        "cess",
        "total",
    ]
    with (FIXTURES / "purchase_register.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        for entry in books:
            taxes = entry["taxes"]
            writer.writerow(
                {
                    "supplier_name": entry["supplier"]["name"],
                    "supplier_gstin": entry["supplier"]["gstin"],
                    "invoice_number": entry["number"],
                    "invoice_date": entry["date"].strftime("%d-%m-%Y"),
                    "irn": "",
                    "place_of_supply": "27",
                    "sub_total": f"{entry['taxable']:.2f}",
                    "gst_rate": "18",
                    "cgst": f"{taxes['cgst']:.2f}",
                    "sgst": f"{taxes['sgst']:.2f}",
                    "igst": f"{taxes['igst']:.2f}",
                    "cess": f"{taxes['cess']:.2f}",
                    "total": f"{entry['total']:.2f}",
                }
            )

    aliases = {
        "version": 1,
        "source": "prior-month approvals in fixtures/README.md",
        "rules": [
            {
                "gstin": suppliers[0]["gstin"],
                "book_invoice": "1015",
                "portal_invoice": "INV/26-27/1015",
                "reason": "Suryodaya strips the INV/26-27/ prefix in the purchase register",
                "source": "month-09 approval, synthetic",
            },
            {
                "gstin": suppliers[0]["gstin"],
                "book_invoice": "1021",
                "portal_invoice": "INV/26-27/1021",
                "reason": "Suryodaya strips the INV/26-27/ prefix in the purchase register",
                "source": "month-09 approval, synthetic",
            },
        ],
    }
    (FIXTURES / "aliases.json").write_text(
        json.dumps(aliases, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    portal, books, suppliers = build()
    write_fixtures(portal, books, suppliers)
    print(f"wrote {len(portal)} portal invoices and {len(books)} purchase rows")
