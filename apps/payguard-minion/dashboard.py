#!/usr/bin/env python3
"""PayGuard Minion dashboard — local web UI, stdlib only.

One command:  python dashboard.py            (http://127.0.0.1:8765)
              python dashboard.py --port 9000

Binds localhost only. Shows sender balance, policy, trustline status
and the audit log; quote / verify-invoice are read-only; every payment
needs an explicit confirmation in the UI and still passes the same
server-side policy checks as the agent tools. Secrets never reach the
page or the logs.
"""
import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import app

HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def require_confirmation(payload: dict) -> list:
    """Payments only run after explicit human confirmation in the UI."""
    if payload.get("confirm") is not True:
        return ["payment not confirmed: tick the confirmation box first"]
    return []


def read_audit(limit: int = 50) -> list:
    entries = []
    if os.path.exists(app.AUDIT_LOG):
        for line in open(app.AUDIT_LOG):
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return list(reversed(entries[-limit:]))


def build_state() -> dict:
    kp = app._sender_keypair()
    allowlist = app.POLICY["allowlist"]
    state = {
        "network": app.POLICY["network"],
        "sender": kp.public_key,
        "balances": app.account_balances(kp.public_key),
        "policy": {
            "per_payment_limit_xlm": app.POLICY["per_payment_limit_xlm"],
            "daily_limit_xlm": app.POLICY["daily_limit_xlm"],
            "approval_above_xlm": app.POLICY["approval_above_xlm"],
            "allowlist": allowlist,
            "spent_today_xlm": app._spent_today(),
        },
        "trustlines": {
            "sender_usdc": app.trustline_status(kp.public_key, "USDC"),
            "receiver_usdc": app.trustline_status(allowlist[0], "USDC")
            if allowlist else None,
        },
        "audit": read_audit(),
    }
    return state


def handle_api(path: str, payload: dict) -> tuple:
    """Route API calls. Returns (status, dict). Policy lives in app.py."""
    try:
        if path == "/api/state":
            return 200, build_state()
        if path == "/api/quote":
            return 200, json.loads(app.quote_remittance(
                str(payload["destination"]), float(payload["amount"]),
                str(payload.get("dest_asset", "USDC")),
                str(payload.get("source_asset", "XLM"))))
        if path == "/api/verify-invoice":
            return 200, json.loads(
                app.verify_invoice(str(payload["invoice_text"])))
        if path == "/api/pay":
            problems = require_confirmation(payload)
            if problems:
                return 400, {"result": "blocked", "reasons": problems}
            return 200, json.loads(app.pay(
                str(payload["destination"]), float(payload["amount"]),
                str(payload.get("memo", ""))[:28]))
        if path == "/api/pay-path":
            problems = require_confirmation(payload)
            if problems:
                return 400, {"result": "blocked", "reasons": problems}
            return 200, app.pay_via_path_logic(
                str(payload["destination"]), float(payload["amount"]),
                str(payload.get("dest_asset", "USDC")))
        if path == "/api/pay-invoice":
            problems = require_confirmation(payload)
            if problems:
                return 400, {"result": "blocked", "reasons": problems}
            return 200, json.loads(
                app.pay_invoice(str(payload["invoice_text"])))
        if path == "/api/trustline":
            problems = require_confirmation(payload)
            if problems:
                return 400, {"result": "blocked", "reasons": problems}
            return 200, app.ensure_trustline(app._sender_keypair(), "USDC")
        return 404, {"error": f"unknown endpoint {path}"}
    except (KeyError, TypeError, ValueError) as exc:
        return 400, {"error": f"bad request: {exc}"}
    except Exception as exc:  # Horizon / config errors, no secrets
        return 500, {"error": str(exc)[:300]}


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PayGuard Minion — Stellar testnet dashboard</title>
<style>
:root{--bg:#0b1020;--card:#141b33;--line:#26305a;--text:#e8ecf8;
--muted:#94a3c8;--accent:#4f7cff;--green:#2fbf71;--red:#ff5d6c;
--amber:#ffb020}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,sans-serif;
background:var(--bg);color:var(--text)}
header{padding:28px 32px 8px}h1{margin:0;font-size:28px}
h1 span{color:var(--accent)}.sub{color:var(--muted);margin-top:4px}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));
gap:16px;padding:20px 32px 40px}
.card{background:var(--card);border:1px solid var(--line);
border-radius:14px;padding:18px}
.card h2{margin:0 0 12px;font-size:16px;letter-spacing:.02em}
.big{font-size:30px;font-weight:700}.muted{color:var(--muted)}
.mono{font-family:ui-monospace,monospace;font-size:12px;word-break:break-all}
label{display:block;margin:10px 0 4px;color:var(--muted);font-size:13px}
input,select,textarea{width:100%;padding:9px 10px;border-radius:8px;
border:1px solid var(--line);background:#0e1430;color:var(--text)}
button{margin-top:14px;padding:10px 16px;border:0;border-radius:9px;
background:var(--accent);color:#fff;font-weight:600;cursor:pointer}
button.pay{background:var(--green)}button:disabled{opacity:.5}
.confirm{display:flex;gap:8px;align-items:flex-start;margin-top:12px;
font-size:13px;color:var(--amber)}.confirm input{width:auto;margin-top:2px}
.meter{height:10px;background:#0e1430;border-radius:6px;overflow:hidden}
.meter div{height:100%;background:var(--accent)}
table{width:100%;border-collapse:collapse;font-size:12.5px}
td,th{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;
vertical-align:top}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:11px;
font-weight:700}.paid{background:#123b28;color:var(--green)}
.blocked{background:#3d1620;color:var(--red)}
.quoted,.ready,.added{background:#14304d;color:#7db4ff}
pre{background:#0e1430;border:1px solid var(--line);border-radius:10px;
padding:12px;white-space:pre-wrap;word-break:break-word;font-size:12.5px;
max-height:300px;overflow:auto}
.wide{grid-column:1/-1}.row{display:flex;justify-content:space-between;
padding:4px 0}
</style></head><body>
<header><h1>🛡️ PayGuard <span>Minion</span></h1>
<div class="sub">An agent that pays on Stellar testnet — inside a cage.
Policy first, human approval, every attempt audited.</div></header>
<main>
<section class="card"><h2>Sender balance</h2>
<div id="balances" class="muted">Loading…</div>
<div class="mono muted" id="sender"></div>
<div class="row"><span>Sender USDC trustline</span><b id="tl-sender">…</b></div>
<div class="row"><span>Receiver USDC trustline</span><b id="tl-receiver">…</b></div>
<label class="confirm"><input type="checkbox" id="confirm-trustline">
<span>I confirm adding a USDC trustline to the sender account.</span></label>
<button id="btn-trustline">Add sender USDC trustline</button></section>

<section class="card"><h2>Policy cage</h2><div id="policy" class="muted">
Loading…</div></section>

<section class="card"><h2>Remittance quote (read-only)</h2>
<label>Destination</label><input id="q-dest">
<label>Amount to deliver</label><input id="q-amount" type="number"
step="any" value="1">
<label>Destination asset</label><select id="q-asset">
<option>USDC</option><option>XLM</option></select>
<button id="btn-quote">Get cheapest route</button>
<pre id="out-quote" hidden></pre></section>

<section class="card"><h2>Path payment — deliver via cheapest route</h2>
<label>Destination</label><input id="p-dest">
<label>Amount to deliver</label><input id="p-amount" type="number"
step="any" value="0.1">
<label>Destination asset</label><select id="p-asset">
<option>USDC</option><option>XLM</option></select>
<label class="confirm"><input type="checkbox" id="confirm-path">
<span>I confirm this payment. Policy is enforced on the source XLM
amount, slippage capped at 2%.</span></label>
<button class="pay" id="btn-path">Pay via path</button>
<pre id="out-path" hidden></pre></section>

<section class="card"><h2>Direct XLM payment</h2>
<label>Destination</label><input id="d-dest">
<label>Amount (XLM)</label><input id="d-amount" type="number" step="any"
value="1">
<label>Memo</label><input id="d-memo" maxlength="28" value="payguard">
<label class="confirm"><input type="checkbox" id="confirm-pay">
<span>I confirm this payment. Allowlist and limits still apply.</span>
</label>
<button class="pay" id="btn-pay">Pay XLM</button>
<pre id="out-pay" hidden></pre></section>

<section class="card"><h2>Invoice verification</h2>
<label>Invoice (JSON or key: value lines)</label>
<textarea id="inv" rows="7"></textarea>
<button id="btn-verify">Verify invoice</button>
<label class="confirm"><input type="checkbox" id="confirm-invoice">
<span>I confirm paying this invoice if verification says ready.</span>
</label>
<button class="pay" id="btn-pay-invoice">Verify &amp; pay invoice</button>
<pre id="out-invoice" hidden></pre></section>

<section class="card wide"><h2>Audit log — every attempt, paid or
blocked</h2><div id="audit" class="muted">Loading…</div></section>
</main>
<script>
const $=id=>document.getElementById(id);
async function api(path,payload){
  const r=await fetch(path,{method:"POST",
    headers:{"Content-Type":"application/json"},
    body:JSON.stringify(payload||{})});
  return r.json();}
function show(id,data){const el=$(id);el.hidden=false;
  el.textContent=JSON.stringify(data,null,2);}
let allowlist=[];
async function refresh(){
  const s=await api("/api/state");
  if(s.error){$("balances").textContent=s.error;return;}
  allowlist=s.policy.allowlist;
  $("sender").textContent=s.sender;
  $("balances").innerHTML=s.balances.map(b=>
    `<div class="row"><span>${b.asset}</span><span class="big">`+
    `${Number(b.balance).toLocaleString()}</span></div>`).join("");
  const tl=t=>t?(t.has_trustline?"✅ yes":"❌ no"):"—";
  $("tl-sender").textContent=tl(s.trustlines.sender_usdc);
  $("tl-receiver").textContent=tl(s.trustlines.receiver_usdc);
  const p=s.policy,pct=Math.min(100,p.spent_today_xlm/
    p.daily_limit_xlm*100);
  $("policy").innerHTML=
    `<div class="row"><span>Per-payment limit</span><b>${p.per_payment_limit_xlm} XLM</b></div>`+
    `<div class="row"><span>Daily limit</span><b>${p.daily_limit_xlm} XLM</b></div>`+
    `<div class="row"><span>Human approval above</span><b>${p.approval_above_xlm} XLM</b></div>`+
    `<div class="row"><span>Spent today</span><b>${p.spent_today_xlm} XLM</b></div>`+
    `<div class="meter"><div style="width:${pct}%"></div></div>`+
    `<label>Allowlist</label>`+p.allowlist.map(a=>
      `<div class="mono">${a}</div>`).join("");
  for(const id of["q-dest","p-dest","d-dest"])
    if(!$(id).value&&allowlist[0])$(id).value=allowlist[0];
  if(!$("inv").value&&allowlist[0])$("inv").value=JSON.stringify(
    {invoice_id:"INV-1",payee:allowlist[0],amount:1,asset:"XLM",
     due_date:"2026-12-20"},null,2);
  $("audit").innerHTML="<table><tr><th>Time (UTC)</th><th>Action</th>"+
    "<th>Result</th><th>Detail</th></tr>"+s.audit.map(e=>{
      const detail=e.tx_hash?`<a style="color:#7db4ff" target="_blank" `+
        `href="https://stellar.expert/explorer/testnet/tx/${e.tx_hash}">`+
        `${e.tx_hash.slice(0,12)}…</a> ledger ${e.ledger||""}`
        :(e.reasons||[]).join("; ");
      const amt=e.amount_xlm??e.amount??"";
      return `<tr><td>${(e.ts||"").slice(0,19).replace("T"," ")}</td>`+
      `<td>${e.action||""}</td><td><span class="pill ${e.result}">`+
      `${e.result||""}</span></td><td>${amt} ${e.dest_asset||""} ${detail}</td></tr>`;
    }).join("")+"</table>";}
async function run(btn,out,path,payload){
  btn.disabled=true;try{show(out,await api(path,payload));}
  finally{btn.disabled=false;refresh();}}
$("btn-quote").onclick=e=>run(e.target,"out-quote","/api/quote",
  {destination:$("q-dest").value,amount:$("q-amount").value,
   dest_asset:$("q-asset").value});
$("btn-path").onclick=e=>run(e.target,"out-path","/api/pay-path",
  {destination:$("p-dest").value,amount:$("p-amount").value,
   dest_asset:$("p-asset").value,confirm:$("confirm-path").checked});
$("btn-pay").onclick=e=>run(e.target,"out-pay","/api/pay",
  {destination:$("d-dest").value,amount:$("d-amount").value,
   memo:$("d-memo").value,confirm:$("confirm-pay").checked});
$("btn-verify").onclick=e=>run(e.target,"out-invoice",
  "/api/verify-invoice",{invoice_text:$("inv").value});
$("btn-pay-invoice").onclick=e=>run(e.target,"out-invoice",
  "/api/pay-invoice",{invoice_text:$("inv").value,
   confirm:$("confirm-invoice").checked});
$("btn-trustline").onclick=e=>run(e.target,"out-quote","/api/trustline",
  {confirm:$("confirm-trustline").checked});
refresh();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep console clean, no bodies
        print(f"{self.command} {self.path}")

    def _send(self, status, body, content_type):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            payload = {}
        status, result = handle_api(self.path, payload)
        self._send(status, json.dumps(result), "application/json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    server = ThreadingHTTPServer((HOST, args.port), Handler)
    print(f"PayGuard dashboard: http://{HOST}:{args.port} "
          "(localhost only, Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
