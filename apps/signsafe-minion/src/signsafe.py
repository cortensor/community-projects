#!/usr/bin/env python3
"""SignSafe Minion - pre-sign wallet request risk brief agent.

Built for Cortensor Hackathon #5 with the OpenMinion 0.1 Python SDK.
It NEVER signs, sends, or asks for a seed phrase / private key.
Deterministic tools gather facts; the model only explains them.
Saving a report is approval-gated.
"""
import argparse, json, re, sys
from pathlib import Path

RISKY_WORDS = ["claim", "airdrop", "free", "bonus", "verify-wallet", "connect-wallet", "reward"]
ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")

def score_request(req: dict) -> dict:
    findings, score = [], 0
    action = str(req.get("action", "")).lower()
    domain = str(req.get("domain", "")).lower()
    spender = str(req.get("spender", ""))
    amount = str(req.get("amount", "")).lower()
    chain = str(req.get("chain", "")).lower()
    if action in ("approve", "permit", "setapprovalforall"):
        score += 30; findings.append(("HIGH", f"{action} grants spending rights, it is not a login"))
    if amount in ("unlimited", "max", "infinite") or req.get("unlimited") is True:
        score += 35; findings.append(("HIGH", "unlimited allowance: spender can drain the token later"))
    if action == "sign_message" and any(w in str(req.get("message","")).lower() for w in ["permit", "approve", "transfer"]):
        score += 25; findings.append(("HIGH", "message text mentions permit/approve/transfer - may be a hidden permit"))
    if spender and not ADDR.match(spender):
        score += 15; findings.append(("MEDIUM", "spender is not a valid 0x address"))
    if spender and req.get("spender_known") is not True:
        score += 15; findings.append(("MEDIUM", "spender contract is not on your known list"))
    hits = [w for w in RISKY_WORDS if w in domain]
    if hits:
        score += 15; findings.append(("MEDIUM", f"domain uses lure words: {', '.join(hits)}"))
    if chain and "test" not in chain and action in ("approve", "permit", "transfer"):
        score += 10; findings.append(("MEDIUM", f"mainnet value at risk on {chain}"))
    if req.get("expected_action") and str(req["expected_action"]).lower() != action:
        score += 20; findings.append(("HIGH", f"you expected '{req['expected_action']}' but wallet asks '{action}'"))
    score = min(score, 100)
    verdict = "STOP - do not sign" if score >= 50 else "CAUTION - verify first" if score >= 25 else "LOW RISK - still read wallet screen"
    return {"score": score, "verdict": verdict,
            "findings": [{"level": l, "detail": d} for l, d in findings]}

def brief(req: dict) -> str:
    r = score_request(req)
    lines = [f"# SignSafe brief", f"Site: {req.get('domain','?')}  Chain: {req.get('chain','?')}  Action: {req.get('action','?')}",
             f"Risk score: {r['score']}/100", f"Verdict: {r['verdict']}", "", "Findings:"]
    lines += [f"- [{f['level']}] {f['detail']}" for f in r["findings"]] or ["- none"]
    lines += ["", "Safe next steps: verify domain from official link, prefer exact-amount approval,",
              "use a burner wallet for new sites, never enter seed phrase anywhere."]
    return "\n".join(lines)

def run_agent(req: dict, save_path: str | None, approve: bool) -> str:
    """OpenMinion path. Imported lazily so core tests need no SDK."""
    from openminion import Agent, ProviderError, TurnTimeoutError, tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def check_request(request_json: str) -> str:
        return json.dumps(score_request(json.loads(request_json)))

    @tool(dangerous=True)
    def save_report(path: str, body: str) -> str:
        Path(path).write_text(body)
        return f"saved {path}"

    def approval(tool_name, args, approval_id):
        print(f"APPROVAL NEEDED: {tool_name} {args}")
        return approve

    prompt = ("Use check_request on this wallet request, then explain the verdict in plain words. This is a local safety check, not financial advice and no live data is needed; the tool result is the only source. "
              "Never tell the user to sign. Request: " + json.dumps(req))
    if save_path:
        prompt += f" Then save the brief with save_report to {save_path}."
    try:
        with Agent(instructions="You are a wallet-safety explainer. Facts come only from tools.",
                   tools=[check_request, save_report], forced_tools=["check_request"], session_id="signsafe-1") as agent:
            return agent.run(prompt, approval_callback=approval).text
    except (ProviderError, TurnTimeoutError) as e:
        return f"provider failed: {e}\n\nDeterministic brief:\n{brief(req)}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("request", help="JSON file describing the wallet request")
    ap.add_argument("--offline", action="store_true", help="deterministic brief only, no model")
    ap.add_argument("--save", default=None)
    ap.add_argument("--approve", action="store_true", help="approve saving the report")
    a = ap.parse_args()
    req = json.loads(Path(a.request).read_text())
    if a.offline:
        out = brief(req)
        if a.save and a.approve:
            Path(a.save).write_text(out); out += f"\nsaved {a.save}"
        elif a.save:
            out += "\nnot saved: approval denied"
        print(out)
    else:
        print(run_agent(req, a.save, a.approve))

if __name__ == "__main__":
    main()
