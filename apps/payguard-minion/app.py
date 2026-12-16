#!/usr/bin/env python3
"""PayGuard Minion — an OpenMinion agent that pays on Stellar testnet
inside hard policy guardrails.

The model can *ask* for a payment. It cannot move money by itself:
deterministic policy code checks the allowlist and limits first, a
human approves the write tool, and every attempt (allowed or blocked)
lands in an append-only audit log.

Testnet only. The sender secret is read from the environment
(PAYGUARD_SENDER_SECRET) or a local .env.testnet file and is never
printed, logged, or sent to the model.
"""
import argparse
import datetime
import json
import os
import re
import sys

from openminion import Agent, ProviderError, TurnTimeoutError, tool
from stellar_sdk import Asset, Keypair, Network, Server, TransactionBuilder

HORIZON = "https://horizon-testnet.stellar.org"
AUDIT_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "audit-log.jsonl")

# Policy: the cage the agent lives in.
POLICY = {
    "network": "testnet",
    "per_payment_limit_xlm": 5.0,
    "daily_limit_xlm": 10.0,
    "approval_above_xlm": 2.0,
    # Filled from PAYGUARD_ALLOWLIST (comma-separated G... addresses).
    "allowlist": [a.strip() for a in
                  os.environ.get("PAYGUARD_ALLOWLIST", "").split(",")
                  if a.strip()],
}


def _sender_keypair() -> Keypair:
    secret = os.environ.get("PAYGUARD_SENDER_SECRET", "")
    if not secret:
        for candidate in (".env.testnet",
                          os.path.join(os.path.dirname(
                              os.path.abspath(__file__)), ".env.testnet")):
            if os.path.exists(candidate):
                for line in open(candidate):
                    if line.startswith("SENDER_SECRET="):
                        secret = line.strip().split("=", 1)[1]
    if not secret:
        raise RuntimeError(
            "Set PAYGUARD_SENDER_SECRET (testnet) or provide .env.testnet")
    return Keypair.from_secret(secret)


def _audit(event: dict) -> None:
    event = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
             **event}
    with open(AUDIT_LOG, "a") as fh:
        fh.write(json.dumps(event) + "\n")


def _spent_today() -> float:
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    total = 0.0
    if os.path.exists(AUDIT_LOG):
        for line in open(AUDIT_LOG):
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("result") == "paid" and e.get("ts", "")[:10] == today:
                total += float(e.get("amount_xlm", 0))
    return total


def policy_check(destination: str, amount_xlm: float) -> dict:
    """Deterministic guardrails. No model opinion involved."""
    reasons = []
    if not destination.startswith("G") or len(destination) != 56:
        reasons.append("destination is not a valid Stellar address")
    if POLICY["allowlist"] and destination not in POLICY["allowlist"]:
        reasons.append("destination is not on the allowlist")
    if amount_xlm <= 0:
        reasons.append("amount must be positive")
    if amount_xlm > POLICY["per_payment_limit_xlm"]:
        reasons.append(
            f"amount {amount_xlm} XLM exceeds per-payment limit "
            f"{POLICY['per_payment_limit_xlm']} XLM")
    spent = _spent_today()
    if spent + amount_xlm > POLICY["daily_limit_xlm"]:
        reasons.append(
            f"daily limit {POLICY['daily_limit_xlm']} XLM would be "
            f"exceeded (already spent {spent} XLM today)")
    return {"allowed": not reasons, "reasons": reasons,
            "spent_today_xlm": spent,
            "needs_human_approval": amount_xlm > POLICY["approval_above_xlm"]}


@tool(min_scope="READ_ONLY", idempotent=True)
def check_policy(destination: str, amount_xlm: float) -> str:
    """Check whether a payment would pass the guardrails, without paying."""
    verdict = policy_check(destination, amount_xlm)
    if not verdict["allowed"]:
        _audit({"action": "check_policy", "destination": destination,
                "amount_xlm": amount_xlm, "result": "blocked",
                "reasons": verdict["reasons"]})
    return json.dumps(verdict, indent=2)


def account_balances(account_id: str) -> list:
    """Live balances for an account, normalised. No secrets involved."""
    account = Server(HORIZON).accounts().account_id(account_id).call()
    return [{
        "asset": "XLM" if b["asset_type"] == "native"
                 else b.get("asset_code", b["asset_type"]),
        "issuer": b.get("asset_issuer"),
        "balance": b["balance"],
        "limit": b.get("limit"),
    } for b in account["balances"]]


@tool(min_scope="READ_ONLY", idempotent=True)
def get_balance() -> str:
    """Return the sender account's testnet balances (XLM and trustlines)."""
    kp = _sender_keypair()
    return json.dumps({"account": kp.public_key,
                       "balances": account_balances(kp.public_key)},
                      indent=2)


@tool(min_scope="WRITE_SAFE", idempotent=False)
def pay(destination: str, amount_xlm: float, memo: str = "") -> str:
    """Pay XLM on Stellar testnet if policy allows. Human-approved tool."""
    verdict = policy_check(destination, amount_xlm)
    if not verdict["allowed"]:
        _audit({"action": "pay", "destination": destination,
                "amount_xlm": amount_xlm, "result": "blocked",
                "reasons": verdict["reasons"]})
        return json.dumps({"result": "blocked", "reasons": verdict["reasons"]})
    kp = _sender_keypair()
    server = Server(HORIZON)
    source = server.load_account(kp.public_key)
    tx = (TransactionBuilder(source, Network.TESTNET_NETWORK_PASSPHRASE,
                             base_fee=100)
          .append_payment_op(destination, Asset.native(), str(amount_xlm))
          .set_timeout(60))
    if memo:
        tx.add_text_memo(memo[:28])
    tx = tx.build()
    tx.sign(kp)
    response = server.submit_transaction(tx)
    _audit({"action": "pay", "destination": destination,
            "amount_xlm": amount_xlm, "result": "paid",
            "tx_hash": response["hash"], "ledger": response["ledger"]})
    return json.dumps({"result": "paid", "tx_hash": response["hash"],
                       "ledger": response["ledger"],
                       "explorer": "https://stellar.expert/explorer/testnet/tx/"
                                   + response["hash"]})


# ---------------------------------------------------------------------------
# Remittance quote (idea #2): cheapest route via Horizon path finding.
# Read-only and deterministic — rates come from the live testnet order
# book / liquidity pools, never from the model. If Horizon finds no
# path, the quote says so instead of inventing a rate.
# ---------------------------------------------------------------------------

BASE_FEE_XLM = 0.00001  # 100 stroops, the fee pay() submits with

# Assets we can quote. USDC issuer is Circle's Stellar testnet issuer;
# override with PAYGUARD_USDC_ISSUER if it ever rotates.
KNOWN_ASSETS = {
    "XLM": Asset.native(),
    "USDC": Asset("USDC", os.environ.get(
        "PAYGUARD_USDC_ISSUER",
        "GBBD47IF6LWK7P7MDEVSCWR7DPUWV3NY3DTQEVFL4NAT4AQH3ZLLFLA5")),
}


def _asset_label(asset_type: str, asset_code: str = "",
                 asset_issuer: str = "") -> str:
    if asset_type == "native":
        return "XLM"
    return f"{asset_code}:{asset_issuer}" if asset_issuer else asset_code


def build_quote(destination: str, amount: float, dest_asset: str,
                source_asset: str, records: list,
                dest_has_trustline: bool = True) -> dict:
    """Pure quote math over Horizon strict-receive records."""
    direct_possible = dest_asset == source_asset
    direct_total = round(amount + BASE_FEE_XLM, 7) if direct_possible else None
    if not records:
        return {
            "result": "no_path",
            "destination": destination,
            "destination_amount": amount,
            "destination_asset": dest_asset,
            "source_asset": source_asset,
            "explanation": (
                f"Horizon found no path to deliver {amount} {dest_asset} "
                f"paying in {source_asset}. No rate is quoted rather "
                "than inventing one; try a different asset pair or "
                "amount."),
        }
    best = min(records, key=lambda r: float(r["source_amount"]))
    source_amount = float(best["source_amount"])
    total_cost = round(source_amount + BASE_FEE_XLM, 7)
    hops = [_asset_label(h.get("asset_type", ""), h.get("asset_code", ""),
                         h.get("asset_issuer", ""))
            for h in best.get("path", [])]
    route = [source_asset, *hops, dest_asset] if hops else \
        [source_asset, dest_asset]
    savings = round(direct_total - total_cost, 7) \
        if direct_total is not None else None
    if direct_possible:
        explanation = (
            f"Delivering {amount} {dest_asset} costs {source_amount} "
            f"{source_asset} via {' -> '.join(route)}, plus the "
            f"{BASE_FEE_XLM} XLM network fee. A direct payment costs "
            f"{direct_total} {source_asset} all-in, so this route "
            f"saves {savings} {source_asset}.")
    else:
        explanation = (
            f"Delivering {amount} {dest_asset} costs {source_amount} "
            f"{source_asset} via {' -> '.join(route)}, plus the "
            f"{BASE_FEE_XLM} XLM network fee. A direct payment is "
            f"not possible across assets without conversion, so the "
            "path payment is the route.")
    quote = {
        "result": "quoted",
        "destination": destination,
        "destination_amount": amount,
        "destination_asset": dest_asset,
        "source_asset": source_asset,
        "source_amount": source_amount,
        "network_fee_xlm": BASE_FEE_XLM,
        "estimated_total_cost": total_cost,
        "route": route,
        "direct_payment_total": direct_total,
        "savings_vs_direct": savings,
        "paths_considered": len(records),
        "explanation": explanation,
    }
    if dest_asset != "XLM" and not dest_has_trustline:
        quote["warning"] = (
            f"destination has no {dest_asset} trustline yet; it must "
            f"add one before it can receive {dest_asset}")
    return quote


@tool(min_scope="READ_ONLY", idempotent=True)
def quote_remittance(destination: str, amount: float,
                     dest_asset: str = "XLM",
                     source_asset: str = "XLM") -> str:
    """Quote the cheapest Stellar testnet route to deliver an amount.

    Uses Horizon strict-receive path finding. Read-only; moves no money.
    """
    dest_asset = dest_asset.upper()
    source_asset = source_asset.upper()
    problems = []
    if not destination.startswith("G") or len(destination) != 56:
        problems.append("destination is not a valid Stellar address")
    if amount <= 0:
        problems.append("amount must be positive")
    for code in (dest_asset, source_asset):
        if code not in KNOWN_ASSETS:
            problems.append(
                f"unknown asset {code}; supported: "
                f"{', '.join(sorted(KNOWN_ASSETS))}")
    if problems:
        return json.dumps({"result": "blocked", "reasons": problems},
                          indent=2)
    server = Server(HORIZON)
    records = server.strict_receive_paths(
        source=[KNOWN_ASSETS[source_asset]],
        destination_asset=KNOWN_ASSETS[dest_asset],
        destination_amount=str(amount)).call()["_embedded"]["records"]
    has_trustline = True
    if dest_asset != "XLM":
        try:
            account = server.accounts().account_id(destination).call()
            has_trustline = any(
                b.get("asset_code") == dest_asset
                and b.get("asset_issuer") ==
                KNOWN_ASSETS[dest_asset].issuer
                for b in account["balances"])
        except Exception:
            has_trustline = False
    quote = build_quote(destination, amount, dest_asset, source_asset,
                        records, has_trustline)
    _audit({"action": "quote_remittance", "destination": destination,
            "amount": amount, "dest_asset": dest_asset,
            "source_asset": source_asset, "result": quote["result"],
            "source_amount": quote.get("source_amount")})
    return json.dumps(quote, indent=2)


# ---------------------------------------------------------------------------
# USDC trustlines + path payment execution: the quote becomes a real
# strict-receive payment. Policy is enforced on the *source* XLM amount
# (what actually leaves the sender), slippage is capped, and a missing
# trustline or path fails honestly instead of forcing the payment.
# ---------------------------------------------------------------------------

def balances_have_trustline(balances: list, asset_code: str) -> bool:
    """Pure check over normalised or raw Horizon balance entries."""
    if asset_code == "XLM":
        return True
    issuer = KNOWN_ASSETS[asset_code].issuer
    return any(
        (b.get("asset") == asset_code or b.get("asset_code") == asset_code)
        and b.get("issuer", b.get("asset_issuer")) == issuer
        for b in balances)


def trustline_status(account_id: str, asset_code: str = "USDC") -> dict:
    asset_code = asset_code.upper()
    try:
        balances = account_balances(account_id)
    except Exception as exc:  # account missing / Horizon error
        return {"account": account_id, "asset": asset_code,
                "has_trustline": False, "error": str(exc)[:200]}
    entry = next((b for b in balances if b["asset"] == asset_code), None)
    return {"account": account_id, "asset": asset_code,
            "issuer": KNOWN_ASSETS[asset_code].issuer
            if asset_code != "XLM" else None,
            "has_trustline": balances_have_trustline(balances, asset_code),
            "balance": entry["balance"] if entry else None}


def ensure_trustline(kp: Keypair, asset_code: str = "USDC") -> dict:
    """Add a trustline for kp if missing. Idempotent; audited."""
    asset_code = asset_code.upper()
    status = trustline_status(kp.public_key, asset_code)
    if status["has_trustline"]:
        return {"result": "already_exists", **status}
    server = Server(HORIZON)
    source = server.load_account(kp.public_key)
    tx = (TransactionBuilder(source, Network.TESTNET_NETWORK_PASSPHRASE,
                             base_fee=100)
          .append_change_trust_op(KNOWN_ASSETS[asset_code])
          .set_timeout(60).build())
    tx.sign(kp)
    response = server.submit_transaction(tx)
    _audit({"action": "add_trustline", "account": kp.public_key,
            "asset": asset_code, "result": "added",
            "tx_hash": response["hash"], "ledger": response["ledger"]})
    return {"result": "added", "account": kp.public_key,
            "asset": asset_code, "tx_hash": response["hash"],
            "ledger": response["ledger"],
            "explorer": "https://stellar.expert/explorer/testnet/tx/"
                        + response["hash"]}


@tool(min_scope="WRITE_SAFE", idempotent=True)
def add_usdc_trustline() -> str:
    """Add a USDC testnet trustline to the sender account if missing."""
    return json.dumps(ensure_trustline(_sender_keypair(), "USDC"),
                      indent=2)


def _path_assets(record: dict) -> list:
    assets = []
    for hop in record.get("path", []):
        if hop.get("asset_type") == "native":
            assets.append(Asset.native())
        else:
            assets.append(Asset(hop["asset_code"], hop["asset_issuer"]))
    return assets


def send_max_for(source_amount: float, slippage_pct: float = 2.0) -> float:
    """Source cap with a small slippage buffer, 7dp Stellar precision."""
    return round(source_amount * (1 + slippage_pct / 100.0), 7)


def pay_via_path_logic(destination: str, amount: float,
                       dest_asset: str = "USDC",
                       source_asset: str = "XLM",
                       slippage_pct: float = 2.0) -> dict:
    """Execute a strict-receive path payment inside the guardrails.

    Quotes first, enforces policy on the source amount, checks the
    destination trustline, then submits. Every outcome is audited.
    """
    dest_asset, source_asset = dest_asset.upper(), source_asset.upper()
    problems = []
    if source_asset != "XLM":
        problems.append("source asset must be XLM (policy limits are "
                        "denominated in XLM)")
    if dest_asset not in KNOWN_ASSETS:
        problems.append(f"unknown asset {dest_asset}; supported: "
                        f"{', '.join(sorted(KNOWN_ASSETS))}")
    if amount <= 0:
        problems.append("amount must be positive")
    if problems:
        _audit({"action": "pay_via_path", "destination": destination,
                "amount": amount, "dest_asset": dest_asset,
                "result": "blocked", "reasons": problems})
        return {"result": "blocked", "reasons": problems}

    server = Server(HORIZON)
    records = server.strict_receive_paths(
        source=[KNOWN_ASSETS[source_asset]],
        destination_asset=KNOWN_ASSETS[dest_asset],
        destination_amount=str(amount)).call()["_embedded"]["records"]
    if not records:
        reasons = [f"Horizon found no path to deliver {amount} "
                   f"{dest_asset} paying in {source_asset}"]
        _audit({"action": "pay_via_path", "destination": destination,
                "amount": amount, "dest_asset": dest_asset,
                "result": "blocked", "reasons": reasons})
        return {"result": "blocked", "reasons": reasons}
    best = min(records, key=lambda r: float(r["source_amount"]))
    source_amount = float(best["source_amount"])
    send_max = send_max_for(source_amount, slippage_pct)

    # Policy bites on what leaves the sender, including slippage cap.
    verdict = policy_check(destination, send_max)
    reasons = list(verdict["reasons"])
    if dest_asset != "XLM" and not trustline_status(
            destination, dest_asset)["has_trustline"]:
        reasons.append(f"destination has no {dest_asset} trustline; "
                       "it must add one before receiving")
    if reasons:
        _audit({"action": "pay_via_path", "destination": destination,
                "amount": amount, "dest_asset": dest_asset,
                "amount_xlm": send_max, "result": "blocked",
                "reasons": reasons})
        return {"result": "blocked", "reasons": reasons,
                "quoted_source_amount": source_amount,
                "send_max_xlm": send_max}

    kp = _sender_keypair()
    source = server.load_account(kp.public_key)
    tx = (TransactionBuilder(source, Network.TESTNET_NETWORK_PASSPHRASE,
                             base_fee=100)
          .append_path_payment_strict_receive_op(
              destination=destination,
              send_asset=KNOWN_ASSETS[source_asset],
              send_max=str(send_max),
              dest_asset=KNOWN_ASSETS[dest_asset],
              dest_amount=str(amount),
              path=_path_assets(best))
          .set_timeout(60).build())
    tx.sign(kp)
    try:
        response = server.submit_transaction(tx)
    except Exception as exc:
        _audit({"action": "pay_via_path", "destination": destination,
                "amount": amount, "dest_asset": dest_asset,
                "amount_xlm": send_max, "result": "failed",
                "error": str(exc)[:300]})
        return {"result": "failed", "error": str(exc)[:300],
                "quoted_source_amount": source_amount,
                "send_max_xlm": send_max}
    _audit({"action": "pay_via_path", "destination": destination,
            "amount": amount, "dest_asset": dest_asset,
            "amount_xlm": source_amount, "send_max_xlm": send_max,
            "result": "paid", "tx_hash": response["hash"],
            "ledger": response["ledger"]})
    return {"result": "paid", "destination": destination,
            "destination_amount": amount, "destination_asset": dest_asset,
            "quoted_source_amount": source_amount,
            "send_max_xlm": send_max,
            "tx_hash": response["hash"], "ledger": response["ledger"],
            "explorer": "https://stellar.expert/explorer/testnet/tx/"
                        + response["hash"]}


@tool(min_scope="WRITE_SAFE", idempotent=False)
def pay_via_path(destination: str, amount: float,
                 dest_asset: str = "USDC") -> str:
    """Deliver an amount via the cheapest path, paying in XLM.

    Quotes first, enforces policy on the source amount, requires the
    destination trustline. Human-approved tool.
    """
    return json.dumps(
        pay_via_path_logic(destination, amount, dest_asset), indent=2)


# ---------------------------------------------------------------------------
# Invoice verification (idea #3): parse, verify deterministically, and
# only then pay through the same guardrails as pay(). Missing fields
# block the invoice — nothing is guessed or hallucinated.
# ---------------------------------------------------------------------------

INVOICE_REQUIRED = ("invoice_id", "payee", "amount", "asset", "due_date")
_INVOICE_ALIASES = {
    "invoice_id": ("invoice_id", "invoice id", "invoice", "id", "number"),
    "payee": ("payee", "destination", "address", "pay to", "wallet"),
    "amount": ("amount", "total", "due amount", "value"),
    "asset": ("asset", "currency", "token"),
    "due_date": ("due_date", "due date", "due", "deadline"),
    "memo": ("memo", "note", "reference", "description"),
}


def parse_invoice(invoice_text: str) -> dict:
    """Parse a JSON or simple 'key: value' text invoice. No guessing."""
    fields: dict = {}
    text = (invoice_text or "").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            lowered = {str(k).strip().lower(): v for k, v in data.items()}
            for field, aliases in _INVOICE_ALIASES.items():
                for alias in aliases:
                    if alias in lowered and lowered[alias] not in ("", None):
                        fields[field] = lowered[alias]
                        break
    except (json.JSONDecodeError, ValueError):
        for line in text.splitlines():
            match = re.match(r"\s*([A-Za-z_ ]+?)\s*[:=]\s*(.+?)\s*$", line)
            if not match:
                continue
            key, value = match.group(1).strip().lower(), match.group(2)
            for field, aliases in _INVOICE_ALIASES.items():
                if key in aliases and field not in fields:
                    fields[field] = value
    if "amount" in fields:
        try:
            fields["amount"] = float(
                str(fields["amount"]).replace(",", "").split()[0])
        except (ValueError, IndexError):
            fields["amount"] = None
    if "asset" in fields:
        fields["asset"] = str(fields["asset"]).strip().upper()
    fields["missing"] = [f for f in INVOICE_REQUIRED
                         if fields.get(f) in (None, "")]
    return fields


def verify_invoice_logic(invoice_text: str, today=None) -> dict:
    """Deterministic invoice verdict: ready, or blocked with reasons."""
    inv = parse_invoice(invoice_text)
    reasons = [f"missing required field: {f}" for f in inv["missing"]]
    if "amount" in inv and inv["amount"] is None \
            and "amount" not in inv["missing"]:
        reasons.append("amount is not a number")
    if inv.get("asset") and inv["asset"] != "XLM":
        reasons.append(
            f"invoice asset {inv['asset']} cannot be paid directly; "
            "only XLM invoices are payable (quote a conversion first)")
    if inv.get("due_date"):
        try:
            due = datetime.date.fromisoformat(str(inv["due_date"])[:10])
            if due < (today or datetime.date.today()):
                reasons.append(f"due date {due.isoformat()} has passed")
        except ValueError:
            reasons.append(
                f"due date {inv['due_date']!r} is not an ISO date "
                "(YYYY-MM-DD)")
    policy = None
    if inv.get("payee") and isinstance(inv.get("amount"), (int, float)):
        policy = policy_check(str(inv["payee"]), float(inv["amount"]))
        reasons.extend(policy["reasons"])
    elif inv.get("payee") and not str(inv["payee"]).startswith("G"):
        reasons.append("payee is not a valid Stellar address")
    verdict = {
        "verdict": "blocked" if reasons else "ready",
        "reasons": reasons,
        "invoice": {k: inv.get(k) for k in
                    (*INVOICE_REQUIRED, "memo")},
        "needs_human_approval": bool(policy and
                                     policy["needs_human_approval"]),
    }
    return verdict


@tool(min_scope="READ_ONLY", idempotent=True)
def verify_invoice(invoice_text: str) -> str:
    """Verify an invoice (JSON or key: value text) without paying."""
    verdict = verify_invoice_logic(invoice_text)
    _audit({"action": "verify_invoice",
            "invoice_id": verdict["invoice"].get("invoice_id"),
            "result": verdict["verdict"], "reasons": verdict["reasons"]})
    return json.dumps(verdict, indent=2)


@tool(min_scope="WRITE_SAFE", idempotent=False)
def pay_invoice(invoice_text: str) -> str:
    """Pay an invoice only if verification says ready. Human-approved."""
    verdict = verify_invoice_logic(invoice_text)
    if verdict["verdict"] != "ready":
        _audit({"action": "pay_invoice",
                "invoice_id": verdict["invoice"].get("invoice_id"),
                "result": "blocked", "reasons": verdict["reasons"]})
        return json.dumps({"result": "blocked",
                           "reasons": verdict["reasons"],
                           "invoice": verdict["invoice"]}, indent=2)
    inv = verdict["invoice"]
    memo = str(inv.get("memo") or inv.get("invoice_id") or "")[:28]
    result = json.loads(pay(str(inv["payee"]), float(inv["amount"]), memo))
    _audit({"action": "pay_invoice", "invoice_id": inv.get("invoice_id"),
            "result": result.get("result"),
            "tx_hash": result.get("tx_hash")})
    return json.dumps({"invoice_id": inv.get("invoice_id"), **result},
                      indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", nargs="?",
                        default="Pay 1 XLM to the allowlisted receiver "
                                "with memo payguard-demo")
    parser.add_argument("--auto-approve", choices=["yes", "no"], default=None)
    args = parser.parse_args()

    def approval(*request) -> bool:
        print(f"\n[approval] {request[0]} {request[1] if len(request) > 1 else ''}")
        if args.auto_approve:
            print(f"[approval] auto: {args.auto_approve}")
            return args.auto_approve == "yes"
        return input("Allow this payment? [yes/no] ").strip().lower() in (
            "yes", "y")

    try:
        with Agent(
            instructions=(
                "You are PayGuard Minion. You help the operator pay on "
                "Stellar testnet inside hard guardrails. Always call "
                "check_policy before pay. For remittance questions, "
                "call quote_remittance and report its route, cost, and "
                "explanation exactly; never invent exchange rates. To "
                "actually deliver a quoted amount in another asset, "
                "call pay_via_path; if it reports a missing trustline, "
                "say so and do not retry. For "
                "invoices, call verify_invoice first and only call "
                "pay_invoice when the verdict is ready; if blocked, "
                "report the exact reasons. If policy blocks a payment, "
                "report the exact reasons and do not retry with a "
                "different destination or amount unless the operator "
                "asks. Never invent transaction hashes; only report "
                "what the pay tool returns. The allowlisted receiver "
                f"is: {POLICY['allowlist'] or 'not configured'}."
            ),
            tools=[check_policy, get_balance, pay, quote_remittance,
                   pay_via_path, add_usdc_trustline,
                   verify_invoice, pay_invoice],
            forced_tools=["check_policy"],
            session_id="payguard-demo",
        ) as agent:
            result = agent.run(args.request, timeout_seconds=300,
                               approval_callback=approval)
        print(result.text)
        return 0
    except (ProviderError, TurnTimeoutError) as exc:
        print(f"provider failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
