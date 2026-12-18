"""Render one self-contained, judge-readable HTML evidence sheet."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from html import escape
from typing import Any


def _money(value: Any) -> str:
    amount = Decimal(str(value)).quantize(Decimal("0.01"))
    sign = "-" if amount < 0 else ""
    whole, fraction = f"{abs(amount):.2f}".split(".")
    if len(whole) > 3:
        last_three = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        integer = ",".join(reversed(groups)) + "," + last_three
    else:
        integer = whole or "0"
    return f"{sign}₹{integer}.{fraction}"


def _period(value: str) -> str:
    text = str(value or "")
    if len(text) == 6 and text.isdigit():
        months = [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ]
        month = int(text[:2])
        if 1 <= month <= 12:
            return f"{months[month - 1]} {text[2:]}"
    return text or "period not set"


def _kind(kind: str) -> str:
    return {
        "ALIAS_CANDIDATE": "Alias memory",
        "AMOUNT_MISMATCH": "Rounding difference",
        "NUMBER_MISMATCH": "Invoice number differs",
        "MISSING_IN_2B": "Missing in 2B",
        "INVALID_GSTIN": "GSTIN check failed",
        "DATE_MISMATCH": "Date differs",
    }.get(kind, kind.replace("_", " ").title())


def _row_outcome(
    row: dict[str, Any],
    review: dict[str, Any] | None,
    committed: bool,
    approval_mode: str = "",
    missing_rows: set[int] | None = None,
) -> tuple[str, str]:
    missing_rows = missing_rows or set()
    if not review:
        return "Open", "No agent review"
    if not row.get("candidates"):
        return "Open", "Rule-escalated (no candidate)"
    proposals = [
        item for item in review.get("validated", []) if item["row_id"] == row["row_id"]
    ]
    if not proposals:
        return (
            "Open",
            "Model omitted; left open" if row["row_id"] in missing_rows else "No proposal returned",
        )
    match_proposal = next(
        (item for item in proposals if item["decision"] == "MATCH"), None
    )
    if match_proposal:
        if match_proposal["accepted"]:
            if committed:
                if approval_mode == "prompt":
                    return "Reviewed", "Operator approved"
                if approval_mode == "allow":
                    return "Reviewed", "Callback auto-allowed once"
                return "Reviewed", "Committed after approval"
            return "Open", "Validated, not committed"
        return "Blocked", match_proposal["validation"].capitalize()
    if row["row_id"] in missing_rows:
        return "Open", "Model omitted; left open"
    return "Open", "Model escalated"


def _issue_links() -> str:
    return (
        '<a href="https://github.com/resilient-tech/india-compliance/issues/5278">#5278</a>'
        ", "
        '<a href="https://github.com/resilient-tech/india-compliance/issues/4642">#4642</a>'
        ", "
        '<a href="https://github.com/resilient-tech/india-compliance/issues/4843">#4843</a>'
    )


def _exception_rows(report: dict[str, Any]) -> str:
    review = (report.get("agent") or {}).get("review")
    committed = bool((report.get("approval") or {}).get("committed"))
    approval_mode = str((report.get("approval") or {}).get("mode") or "")
    missing_rows = set(
        ((report.get("agent") or {}).get("run") or {}).get("missing_row_ids") or []
    )
    rows = []
    for row in report["reconciliation"]["exceptions"]:
        outcome, detail = _row_outcome(
            row, review, committed, approval_mode, missing_rows
        )
        suggested = ", ".join(
            escape(candidate["portal_invoice"]) for candidate in row["candidates"]
        )
        if not suggested:
            suggested = "No close document"
        two_b_itc = ""
        if row.get("candidates"):
            two_b_itc = _money(
                Decimal(str(row["tax_total"]))
                - Decimal(str(row["candidates"][0]["delta_tax"]))
            )
        else:
            two_b_itc = "—"
        color = (
            "good" if outcome == "Reviewed" else "bad" if outcome == "Blocked" else "open"
        )
        rows.append(
            f"""
            <tr>
              <td class="num" data-label="Row">{row['row_id']}</td>
              <td data-label="Supplier">{escape(row['supplier_name'])}</td>
              <td class="mono" data-label="Book invoice">{escape(row['book_invoice'])}</td>
              <td class="mono" data-label="GSTR-2B candidate">{suggested}</td>
              <td data-label="Why it differs">{escape(_kind(row['kind']))}</td>
              <td class="num" data-label="Book ITC">{_money(row['tax_total'])}</td>
              <td class="num" data-label="GSTR-2B ITC">{two_b_itc}</td>
              <td data-label="Outcome"><span class="outcome {color}">{escape(outcome)}</span><span class="detail">{escape(detail)}</span></td>
            </tr>
            """
        )
    return "\n".join(rows)


def _portal_only_rows(report: dict[str, Any]) -> str:
    rows = []
    for portal in report["reconciliation"]["portal_only"]:
        tax = Decimal(str(portal["igst"])) + Decimal(str(portal["cgst"]))
        tax += Decimal(str(portal["sgst"])) + Decimal(str(portal["cess"]))
        status = "Open" if portal["itc_eligible"] else "Ineligible"
        detail = (
            "Not in purchase register"
            if portal["itc_eligible"]
            else "Marked ITC-ineligible"
        )
        rows.append(
            f"""
            <tr>
              <td class="mono" data-label="2B invoice">{escape(portal['invoice_number'])}</td>
              <td data-label="Supplier">{escape(portal['supplier_name'])}</td>
              <td class="num" data-label="ITC">{_money(tax)}</td>
              <td data-label="Outcome"><span class="outcome open">{escape(status)}</span><span class="detail">{escape(detail)}</span></td>
            </tr>
            """
        )
    return "\n".join(rows)


def _find_trap(report: dict[str, Any]) -> dict[str, Any] | None:
    for row in report["reconciliation"]["exceptions"]:
        if row["kind"] == "NUMBER_MISMATCH":
            return row
    return None


def _trap_block(report: dict[str, Any], asset_prefix: str = "../") -> str:
    trap = _find_trap(report)
    if not trap:
        return ""
    review = (report.get("agent") or {}).get("review") or {}
    proposals = [
        item
        for item in review.get("validated", [])
        if item["row_id"] == trap["row_id"]
    ]
    rejected = [
        item for item in proposals if item["decision"] == "MATCH" and not item["accepted"]
    ]
    candidate = trap["candidates"][0] if trap["candidates"] else None
    portal_number = candidate["portal_invoice"] if candidate else "no candidate"
    if rejected:
        model_line = (
            "The model proposed this match. The deterministic validator rejected it "
            f"because {escape(str(rejected[0]['validation']))}."
        )
    else:
        run = (report.get("agent") or {}).get("run") or {}
        if trap["row_id"] in set(run.get("missing_row_ids") or []):
            model_line = (
                "The model omitted this row; code left it open. A "
                f"<a href=\"{asset_prefix}tests/test_engine.py\">unit test</a> forces the "
                "wrong-number proposal and confirms that the validator rejects it."
            )
        else:
            model_line = (
                f"The model escalated this row. A <a href=\"{asset_prefix}tests/test_engine.py\">unit test</a> "
                "forces the same wrong-number proposal and confirms that the validator rejects it."
            )
    return f"""
    <aside class="trap" aria-label="Wrong invoice number guardrail">
      <div>
        <p class="trap-title">The wrong-number trap</p>
        <p>Book invoice <strong class="mono">{escape(trap['book_invoice'])}</strong>
        and GSTR-2B invoice <strong class="mono">{escape(portal_number)}</strong>
        share the same GSTIN, date and amount. No approved alias links them.</p>
        <p class="small">{model_line}</p>
      </div>
      <span class="stamp red">Blocked</span>
    </aside>
    """


def render_html(report: dict[str, Any], asset_prefix: str = "../") -> str:
    agent = report.get("agent") or {}
    review = agent.get("review") or {}
    approval = report.get("approval") or {}
    claim = report["claim"]
    counts = report["counts"]
    committed = bool(approval.get("committed"))
    approval_mode = str(approval.get("mode") or "")
    validated_matches = [
        item for item in review.get("accepted", []) if item.get("decision") == "MATCH"
    ]
    accepted_matches = [
        item for item in review.get("accepted", []) if item.get("decision") == "MATCH"
    ]
    if not committed:
        accepted_matches = []
    claimed = claim["claimed_itc"]
    blocked = claim["blocked_itc"]
    open_register = len(report["reconciliation"]["exceptions"]) - len(accepted_matches)
    open_portal = len(report["reconciliation"]["portal_only"])
    trap = _find_trap(report)
    trap_count = sum(
        1
        for row in report["reconciliation"]["exceptions"]
        if row["kind"] == "NUMBER_MISMATCH"
    )
    trap_tax = _money(trap["tax_total"]) if trap else ""
    period = _period(report.get("period", ""))
    generated = str(report.get("generated_at", ""))[:10]
    model_label = escape(
        str(agent.get("model_label") or "not supplied")
    )
    run_facts = agent.get("run") or {}
    run_calls = run_facts.get("calls") or []
    provider_measured = str(
        agent.get("provider_measured")
        or run_facts.get("provider_measured")
        or (run_calls[0].get("provider_measured") if run_calls else "")
        or "not reported"
    )
    model_role_measured = str(
        agent.get("model_role_measured")
        or run_facts.get("model_role_measured")
        or (run_calls[0].get("model_role_measured") if run_calls else "")
        or "not reported"
    )
    stats = run_facts.get("stats") or {}
    totals = report.get("totals") or {}
    duration = totals.get("duration_ms", stats.get("duration_ms"))
    duration_line = (
        f"{Decimal(str(duration)) / Decimal(1000):.1f} s" if duration is not None else "not recorded"
    )
    accepted_count = len(accepted_matches)
    model_rows = len(agent.get("model_row_ids") or [])
    proposed_matches = sum(
        1 for item in review.get("proposals", []) if item.get("decision") == "MATCH"
    )
    rejected_matches = len(approval.get("blocked_wrong_number_proposals") or [])
    total_llm_calls = totals.get("llm_calls", stats.get("llm_calls", "n/a"))
    total_tool_calls = totals.get("tool_calls", stats.get("tool_calls", "n/a"))
    local_provider = provider_measured == "ollama"
    held_back_note = ""
    if committed:
        accepted_ids = {item["row_id"] for item in accepted_matches}
        open_book_itc = sum(
            (
                Decimal(str(row["tax_total"]))
                for row in report["reconciliation"]["exceptions"]
                if row["row_id"] not in accepted_ids
            ),
            Decimal("0.00"),
        )
        rounding_excess = sum(
            (
                Decimal(str(candidate["delta_tax"]))
                for row in report["reconciliation"]["exceptions"]
                if row["row_id"] in accepted_ids
                for candidate in row.get("candidates", [])[:1]
            ),
            Decimal("0.00"),
        )
        if open_book_itc + rounding_excess == Decimal(str(blocked)):
            held_back_note = (
                f"The {_money(blocked)} held back is {_money(open_book_itc)} of open "
                f"Book ITC plus {_money(rounding_excess)} of rounding excess on the "
                "reviewed rows."
            )
    portal_extra = ""
    if trap and trap.get("candidates"):
        portal_extra = (
            f' The {escape(trap["candidates"][0]["portal_invoice"])} candidate on row '
            f'{trap["row_id"]} is the other unmatched 2B document; it stays with that row.'
        )
    if committed:
        hero_number = f"₹{_money(claimed)[1:]} of ITC has GSTR-2B evidence"
        hero_copy = (
            f"{counts['exact'] + accepted_count} of {counts['purchase_rows']} register invoices "
            f"now have a match. {open_register} register exceptions remain open, holding "
            f"{_money(blocked)} back from the register. {open_portal} more GSTR-2B documents "
            "have no close purchase candidate."
        )
    else:
        hero_number = f"₹{_money(claim['exact_itc'])[1:]} locked by exact rules"
        hero_copy = (
            f"{counts['exact']} of {counts['purchase_rows']} register invoices match at paise "
            f"precision. {open_register} exceptions and {open_portal} GSTR-2B rows with no close book candidate are open."
        )
    stamp_block = f"""
      <div class="stamp-row">
        <span class="stamp green">Exact {counts['exact']}</span>
        <span class="stamp gold">Reviewed {accepted_count}</span>
        <span class="stamp red">Unresolved {open_register} register</span>
      </div>
    """
    if trap:
        stamp_block += (
            f'<p class="small stamp-note">{trap_count} wrong-number trap'
            f'{"s" if trap_count != 1 else ""} never enter{"s" if trap_count == 1 else ""} the claimed set. '
            f'It carries {escape(trap_tax)} of ITC.</p>'
        )
    if committed:
        if approval_mode == "prompt":
            approval_line = (
                "Approved once by the operator through the OpenMinion approval callback."
            )
        elif approval_mode == "allow":
            approval_line = (
                "Callback allowed once by --approval allow (unattended run; no human prompted)."
            )
        else:
            approval_line = "Committed after an OpenMinion approval callback."
    elif approval.get("review_complete") is False:
        approval_line = "Review incomplete; no reviewed match was committed."
    else:
        approval_line = "No reviewed match was committed."
    model_output_note = (
        f"{proposed_matches} match proposal{'s' if proposed_matches != 1 else ''} from the model. "
        + (
            f"{len(validated_matches)} passed the code validator and were committed. "
            if committed
            else f"{len(validated_matches)} passed the code validator but none were committed. "
        )
        + f"{rejected_matches} match proposal{'s' if rejected_matches != 1 else ''} "
        + ("was" if rejected_matches == 1 else "were")
        + " blocked."
        if review
        else "Deterministic mode: no model was called."
    )
    rule_rows = len(agent.get("rule_only_row_ids") or [])
    row_scope_line = (
        f"The model reviewed {model_rows} rows with a close candidate. "
        f"{rule_rows} rows with no same-GSTIN candidate were escalated by rule in code."
        if review
        else "No model review was requested."
    )
    code_links = (
        f'<a href="{asset_prefix}src/two_b_sieve/engine.py">exact matcher and validator</a>, '
        f'<a href="{asset_prefix}src/two_b_sieve/agent.py">prompt, approval callback and write tool</a>, '
        f'<a href="{asset_prefix}src/two_b_sieve/render.py">this report</a>'
    )
    trap_block = _trap_block(report, asset_prefix)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>2B-Sieve · GSTR-2B {escape(period)}</title>
  <style>
    :root {{
      --paper: #f4efe4;
      --sheet: #fbf8ef;
      --ink: #16213a;
      --muted: #5d6678;
      --rule: rgba(22, 33, 58, 0.16);
      --rule-soft: rgba(22, 33, 58, 0.08);
      --red: #a93628;
      --green: #23684a;
      --gold: #8d6a20;
    }}
    * {{ box-sizing: border-box; }}
    html {{ background: var(--paper); }}
    body {{
      margin: 0;
      color: var(--ink);
      background-color: var(--paper);
      background-image:
        repeating-linear-gradient(
          to bottom,
          transparent 0,
          transparent 31px,
          rgba(22, 33, 58, 0.055) 31px,
          rgba(22, 33, 58, 0.055) 32px
        );
      font-family: Georgia, "Times New Roman", serif;
      line-height: 1.5;
      font-size: 16px;
    }}
    a {{ color: var(--ink); text-underline-offset: 3px; text-decoration-thickness: 1px; }}
    a:hover {{ color: var(--red); }}
    a:focus-visible {{ outline: 2px solid var(--red); outline-offset: 3px; }}
    .wrap {{ max-width: 1180px; margin: 0 auto; padding: 40px 32px 72px; }}
    header {{ display: flex; justify-content: space-between; gap: 24px; align-items: baseline; border-bottom: 2px solid var(--ink); padding-bottom: 16px; }}
    .brand {{ display: flex; align-items: baseline; gap: 12px; }}
    .brand strong {{ font-size: 22px; letter-spacing: 0.01em; }}
    .brand span, .meta {{ color: var(--muted); font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-size: 12px; }}
    .hero {{ display: grid; grid-template-columns: minmax(0, 1.45fr) minmax(300px, 0.8fr); gap: 48px; align-items: start; padding: 28px 0 40px; }}
    .context {{ margin: 22px 0 0; max-width: 1180px; color: var(--muted); font-family: Helvetica, Arial, sans-serif; font-size: 18px; }}
    .hero h1 {{ margin: 0; font-size: clamp(2.4rem, 5vw, 4.4rem); line-height: 1.04; font-weight: 600; letter-spacing: -0.025em; }}
    .hero h1 .route {{ color: var(--red); }}
    .hero p {{ max-width: 680px; font-size: 18px; color: var(--muted); }}
    .hero p.lede {{ color: var(--ink); font-size: 20px; }}
    .slip {{ background: var(--sheet); border: 1px solid var(--rule); border-radius: 14px; padding: 28px; box-shadow: 0 1px 2px rgba(22, 33, 58, 0.06); }}
    .slip .label {{ color: var(--muted); font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-size: 12px; }}
    .slip .figure {{ font-size: 16px; margin: 12px 0 20px; }}
    .slip .figure strong {{ display: block; font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-size: 40px; font-weight: 600; letter-spacing: -0.04em; font-variant-numeric: tabular-nums; }}
    .stamp-row {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }}
    .stamp {{ display: inline-block; border: 3px solid currentColor; border-radius: 7px; padding: 7px 12px; font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-size: 18px; font-weight: 700; line-height: 1; transform: rotate(-2deg); }}
    .stamp.green {{ color: var(--green); }}
    .stamp.gold {{ color: var(--gold); }}
    .stamp.red {{ color: var(--red); }}
    .stamp-note {{ margin: 16px 0 0; color: var(--muted); }}
    .small {{ font-size: 13px; color: var(--muted); }}
    .mono {{ font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-variant-numeric: tabular-nums; }}
    .facts {{ display: flex; flex-wrap: wrap; gap: 12px 28px; border-top: 1px solid var(--rule); border-bottom: 1px solid var(--rule); padding: 16px 0; margin: 0 0 36px; }}
    .fact {{ display: flex; gap: 10px; align-items: baseline; }}
    .fact dt {{ color: var(--muted); font-size: 13px; }}
    .fact dd {{ margin: 0; font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-weight: 600; }}
    section {{ padding: 28px 0 20px; border-top: 1px solid var(--rule); }}
    h2 {{ margin: 0 0 8px; font-size: 25px; font-weight: 600; letter-spacing: -0.01em; }}
    h3 {{ margin: 24px 0 8px; font-size: 17px; font-weight: 600; }}
    section > p {{ margin: 0 0 18px; color: var(--muted); max-width: 800px; }}
    .trap {{ display: flex; justify-content: space-between; gap: 24px; align-items: center; background: var(--sheet); border: 1px solid var(--rule); border-radius: 14px; padding: 24px 28px; margin: 20px 0; }}
    .trap p {{ margin: 0 0 8px; }}
    .trap-title {{ font-weight: 600; font-size: 18px; }}
    .trap .stamp {{ font-size: 24px; padding: 10px 16px; white-space: nowrap; }}
    .table-wrap {{ overflow-x: auto; border: 1px solid var(--rule); border-radius: 12px; background: rgba(251, 248, 239, 0.72); }}
    table {{ width: 100%; border-collapse: collapse; min-width: 860px; font-size: 14px; }}
    th {{ text-align: left; font-weight: 600; color: var(--muted); font-size: 12px; border-bottom: 1px solid var(--rule); padding: 12px 14px; white-space: nowrap; }}
    td {{ padding: 13px 14px; border-bottom: 1px solid var(--rule-soft); vertical-align: top; }}
    tr:last-child td {{ border-bottom: 0; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
    .outcome {{ display: inline-block; font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-size: 12px; font-weight: 700; }}
    .outcome.good {{ color: var(--green); }}
    .outcome.bad {{ color: var(--red); }}
    .outcome.open {{ color: var(--gold); }}
    .detail {{ display: block; color: var(--muted); font-size: 12px; margin-top: 2px; max-width: 250px; }}
    .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 32px; }}
    .plain-list {{ margin: 0; padding-left: 20px; color: var(--muted); }}
    .plain-list li {{ margin: 8px 0; }}
    code, pre {{ font-family: "SFMono-Regular", Menlo, Consolas, monospace; }}
    pre {{ background: var(--ink); color: var(--sheet); border-radius: 12px; padding: 20px; overflow-x: auto; font-size: 13px; line-height: 1.6; }}
    .run-facts {{ display: flex; flex-wrap: wrap; gap: 8px 24px; color: var(--muted); font-size: 13px; margin: 14px 0 20px; }}
    .run-facts b {{ color: var(--ink); font-weight: 600; }}
    footer {{ border-top: 2px solid var(--ink); margin-top: 28px; padding-top: 16px; color: var(--muted); font-size: 13px; }}
    footer p {{ margin: 6px 0; }}
    @media (max-width: 900px) {{
      .wrap {{ padding: 28px 20px 52px; }}
      .hero {{ grid-template-columns: 1fr; gap: 28px; padding: 32px 0; }}
      .hero h1 {{ font-size: clamp(2.2rem, 10vw, 3.7rem); }}
      .two-col {{ grid-template-columns: 1fr; }}
      .trap {{ align-items: flex-start; }}
      header {{ align-items: flex-start; flex-direction: column; gap: 6px; }}
    }}
    @media (max-width: 700px) {{
      .table-wrap {{ background: transparent; border: 0; overflow: visible; }}
      table {{ min-width: 0; width: 100%; }}
      thead {{ display: none; }}
      table, tbody, tr, td {{ display: block; width: 100%; }}
      tr {{ background: rgba(251, 248, 239, 0.72); border: 1px solid var(--rule); border-radius: 12px; margin: 0 0 12px; padding: 8px 14px; }}
      td {{ border: 0; padding: 5px 0; }}
      td::before {{ content: attr(data-label); display: block; color: var(--muted); font-size: 11px; line-height: 1.2; }}
      td.num {{ text-align: left; }}
      .detail {{ max-width: none; }}
      pre {{ font-size: 12px; }}
    }}
    @media (max-width: 520px) {{
      .trap {{ flex-direction: column; }}
      .stamp-row .stamp {{ font-size: 15px; }}
      .slip {{ padding: 22px; }}
    }}
    @media print {{
      body {{ background: white; }}
      .wrap {{ max-width: none; padding: 0; }}
      a {{ color: inherit; }}
    }}
  </style>
</head>
<body>
  <main class="wrap">
    <header>
      <div class="brand">
        <strong>2B-Sieve</strong>
        <span>GSTR-2B · {escape(period)}</span>
      </div>
      <div class="meta">Synthetic holdout · {escape(generated)} · <a href="{asset_prefix}demo/2b-sieve-demo.mp4">Demo video</a></div>
    </header>
    <p class="context">For a small Indian CA practice: reconcile a client's purchase register against the government's GSTR-2B statement. Python locks exact matches; a local OpenMinion agent only proposes the exceptions. The claim in question is input tax credit (ITC).</p>

    <section class="hero" style="border-top: 0; padding-top: 18px;">
      <div>
        <h1>{escape(hero_number)}</h1>
        <p class="lede">{escape(hero_copy)}</p>
        <p>The register totals {_money(report['reconciliation']['register_itc_total'])}.
        GSTR-2B makes {_money(report['reconciliation']['gstr2b_eligible_itc_total'])} eligible.
        The gap is not hidden in a percentage; every rupee is a named row below.</p>
      </div>
      <div class="slip">
        <p class="label">Approval state</p>
        <div class="figure">
          <span>{escape(approval_line)}</span>
          <strong>{_money(claim['claimed_itc'])}</strong>
        </div>
        {stamp_block}
      </div>
    </section>

    <dl class="facts">
      <div class="fact"><dt>Exact matches</dt><dd>{counts['exact']}</dd></div>
      <div class="fact"><dt>Exceptions after exact</dt><dd>{counts['exceptions']}</dd></div>
      <div class="fact"><dt>Candidate rows sent</dt><dd>{model_rows}</dd></div>
      <div class="fact"><dt>Reviewed matches</dt><dd>{accepted_count}</dd></div>
      <div class="fact"><dt>2B no close book row</dt><dd>{counts['portal_only']}</dd></div>
      <div class="fact"><dt>Exact ITC</dt><dd>{_money(claim['exact_itc'])}</dd></div>
      <div class="fact"><dt>Reviewed ITC</dt><dd>{_money(claim['reviewed_itc'])}</dd></div>
    </dl>

    <section>
      <h2>{counts['exceptions']} rows the exact matcher could not settle</h2>
      <p>The exact ring takes only same GSTIN, same invoice number, same date and every amount at paise precision. Everything else is evidence for a person, not an automatic claim.</p>
      {trap_block}
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Row</th><th>Supplier</th><th>Book invoice</th><th>GSTR-2B candidate</th><th>Why it differs</th><th class="num">Book ITC</th><th class="num">GSTR-2B ITC</th><th>Outcome</th></tr>
          </thead>
          <tbody>
            {_exception_rows(report)}
          </tbody>
        </table>
      </div>
      <p class="small">Reviewed ITC is the sum of the GSTR-2B ITC column. Book ITC stays visible so the ₹2.50 and ₹3.00 rounding differences are not hidden.</p>
      {f'<p class="small">{held_back_note}</p>' if held_back_note else ''}
      <h3>{counts['portal_only']} GSTR-2B documents have no close purchase candidate</h3>
      <p class="small">Portal documents that stay close to one purchase row are shown beside that row. This table counts only 2B documents with no close purchase counterpart.{portal_extra}</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>2B invoice</th><th>Supplier</th><th class="num">ITC</th><th>Outcome</th></tr></thead>
          <tbody>{_portal_only_rows(report)}</tbody>
        </table>
      </div>
    </section>

    <section>
      <h2>What the local agent did</h2>
      <div class="two-col">
        <div>
          <h3>Model work</h3>
          <p>The model sees only candidate evidence and prior-month alias rules. It cannot write a match. Its only output is a typed proposal or an escalation.</p>
          <ul class="plain-list">
            <li>Operator label: <strong>{model_label}</strong> (supplied by the operator, not an SDK-measured field)</li>
            <li>SDK provider: <span class="mono">{escape(provider_measured)}</span>; SDK model role: <span class="mono">{escape(model_role_measured)}</span></li>
            <li>{escape(row_scope_line)}</li>
            <li>{escape(model_output_note)}</li>
            <li>Rows covered: {len(review.get('validated', []))}/{len(report['reconciliation']['exceptions'])} ({model_rows} model, {rule_rows} rule); model omissions: {len(run_facts.get('missing_row_ids', []))}</li>
          </ul>
        </div>
        <div>
          <h3>Code work</h3>
          <p>The validator checks GSTIN, date, invoice number or explicit alias, tolerance, ITC eligibility and unused portal documents. Only then can the write tool receive a batch id.</p>
          <ul class="plain-list">
            <li>{escape(approval_line)}</li>
            <li>Cap check: claimed ITC ≤ eligible ITC · {escape('pass' if report['guardrails'].get('claimed_le_eligible') else 'fail')}</li>
            <li><a href="{asset_prefix}tests/test_engine.py">Unit test</a>: a forced wrong-number proposal is rejected before it can be claimed.</li>
            <li>Flow: {code_links}</li>
          </ul>
        </div>
      </div>
      <h3>Real run evidence</h3>
      <div class="run-facts">
        <span><b>Run</b> {escape(str(run_facts.get('run_id') or 'not recorded'))}</span>
        <span><b>Session</b> <span class="mono">{escape(str(report.get('session_id') or 'n/a'))}</span></span>
        <span><b>Provider (SDK)</b> {escape(provider_measured)}</span>
        <span><b>SDK model role</b> {escape(model_role_measured)}</span>
        <span><b>Operator label</b> {model_label}</span>
        <span><b>Model batches</b> {escape(str(totals.get('model_batches', 'n/a')))}</span>
        <span><b>LLM calls</b> {escape(str(total_llm_calls))}</span>
        <span><b>Tool calls</b> {escape(str(total_tool_calls))}</span>
        <span><b>Duration</b> {escape(duration_line)}</span>
      </div>
      <p class="small">The full typed run, including every proposal and approval decision, is in <a href="{asset_prefix}demo/evidence/run.json">demo/evidence/run.json</a>. The <a href="{asset_prefix}README.md">README</a> has the clean-clone steps.</p>
    </section>

    <section>
      <h2>Run the same fixture</h2>
      <p>The {counts['purchase_rows']}-invoice fixture is synthetic and labelled. No client GSTIN, invoice or price is used. A clean clone, Ollama and Python 3.11 are the only prerequisites.</p>
      <pre><code>python3.11 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
ollama pull qwen2.5:3b
export OPENMINION_HOME="$PWD/.openminion-home"
export OPENMINION_DATA_ROOT="$PWD/.openminion-home/.openminion"
.venv/bin/openminion setup --provider ollama --model qwen2.5:3b --no-chat
.venv/bin/python -m two_b_sieve run --approval allow --model-label "Ollama qwen2.5:3b"</code></pre>
      <p class="small">Deterministic baseline without a model: <span class="mono">.venv/bin/python -m two_b_sieve analyze</span></p>
    </section>

    <footer>
      <p>2B-Sieve is a local reconciliation tool, not tax advice. It does not file a return or upload anything. GSTR-2B B2B invoices only; credit notes, imports, ISD and reverse charge are out of scope.</p>
      <p>Built on OpenMinion 0.1.27. User-problem evidence: india-compliance issues {_issue_links()}. The fixture is synthetic; portal field names follow a public Sandbox sample.</p>
      <p class="mono">No login · no wallet · {'no cloud model · ' if local_provider else ''}no API key</p>
    </footer>
  </main>
</body>
</html>
"""
