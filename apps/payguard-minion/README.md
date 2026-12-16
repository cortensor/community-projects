# PayGuard Minion

**An OpenMinion agent that pays on Stellar — inside a cage.**

Built for **Cortensor Hackathon #5** (OpenMinion Builder Challenge)
and **Stellar Hacks: Full Orbit**. As of 13 Dec 2026, no other
Cortensor entry connects OpenMinion to a payment network (GitHub
search: `openminion stellar` = 0 repos; `openminion remittance` = 0).

The model can *ask* for a payment. It cannot move money by itself:

1. **Deterministic policy code** checks every request first:
   destination allowlist, per-payment limit (5 XLM), daily limit
   (10 XLM), positive amount, valid address.
2. **A human approves** the write tool (`pay`, `WRITE_SAFE` scope)
   through OpenMinion's approval callback.
3. **Every attempt is audited** — paid or blocked — in an append-only
   `audit-log.jsonl`.
4. The agent reports only what the tool returns: a real testnet
   transaction hash, or the exact policy reasons it was blocked.

## Features

- **Guarded payments** — `check_policy` + human-approved `pay`, as above.
- **Remittance quote** (`quote_remittance`, read-only) — asks Horizon
  strict-receive path finding for the cheapest route to deliver an
  amount (XLM or testnet USDC), compares it with a direct payment,
  and explains the route and cost in plain English. If no path
  exists, it says so — rates are never invented. It also warns when
  the destination has no trustline for the destination asset.
- **Path payment execution** (`pay_via_path`, human-approved) — turns
  the quote into a real strict-receive payment: send XLM, deliver
  USDC. Policy is enforced on the source amount (what leaves the
  sender), slippage is capped at 2% via `send_max`, and a missing
  destination trustline or missing path blocks honestly.
- **USDC trustlines** (`add_usdc_trustline`) — idempotent trustline
  setup for Circle's testnet USDC issuer (override with
  `PAYGUARD_USDC_ISSUER`); trustline status is checked in quotes,
  path payments, and the dashboard.
- **Web dashboard** (`dashboard.py`, stdlib only, localhost) — sender
  balance, policy cage with spent-today meter, trustline status,
  quote / path-pay / direct-pay / invoice forms, and the audit log.
  Every payment needs an explicit confirmation tick in the UI and
  still passes the same server-side policy checks.
- **Invoice verification** (`verify_invoice` + `pay_invoice`) — parses
  a JSON or simple `key: value` text invoice, then verifies
  deterministically: required fields present (missing = blocked,
  never guessed), payee on the allowlist, amount within policy
  limits, valid address, due date not past, XLM only. `pay_invoice`
  pays through the same guardrails only when the verdict is `ready`.

```bash
python app.py "Quote delivering 1 USDC to the allowlisted receiver, paying in XLM"
python app.py "Verify this invoice and pay it if ready: {\"invoice_id\":\"INV-1\",\"payee\":\"G...\",\"amount\":1.0,\"asset\":\"XLM\",\"due_date\":\"2026-12-20\"}"
```

## Proof (Stellar testnet, 13 Dec 2026)

- ✅ 1 XLM to the allowlisted receiver:
  [`9da1d072…09dc3`](https://stellar.expert/explorer/testnet/tx/9da1d072b00c2b36aea4ae5ddaea792330d43d0098c06956ce0e725c51309dc3),
  ledger 6224291
- ⛔ 50 XLM: blocked — exceeds per-payment and daily limits
- ⛔ 1 XLM to a non-allowlist address: blocked — not on the allowlist
- 💱 Quote: delivering 1 USDC costs 0.420986 XLM via Horizon path
  finding (13 Dec 2026), with a warning that the receiver has no
  USDC trustline yet
- 🔗 USDC trustlines added live: sender
  [`b7360f9c…2442`](https://stellar.expert/explorer/testnet/tx/b7360f9c4542bc07c265be3e2b14cd1e4301aa91fad1b8c9960e973f2dd42442)
  (ledger 6226706), receiver
  [`f84c75d3…4992`](https://stellar.expert/explorer/testnet/tx/f84c75d31003029fb69b647f29d2fdc7cf572ddc54fd915ef5724d8d88315492)
  (ledger 6226707)
- 🚀 Path payment executed: **0.1 USDC delivered for 0.0420992 XLM**
  (send_max 0.0429412 with 2% slippage cap):
  [`6abf384c…2db6`](https://stellar.expert/explorer/testnet/tx/6abf384c437a76cc51c6b4580658c6b7a57166e7f0106ccd5d49bc5e4de82db6),
  ledger 6226708; receiver USDC balance verified 0.1000000 after
- 🧾 Invoice INV-2026-001 verified `ready` and paid 1 XLM:
  [`85e52682…cc82b`](https://stellar.expert/explorer/testnet/tx/85e5268237417a957595ab44f14e5efc2b5c503ce5c7e78ea6b91375a25cc82b),
  ledger 6225986; a non-allowlist 50 XLM invoice was blocked with
  exact reasons

## Install

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

You need a funded Stellar **testnet** account (Friendbot) and a model
provider. Secrets stay in environment variables, never in source:

```bash
export PAYGUARD_SENDER_SECRET=S...        # testnet only
export PAYGUARD_ALLOWLIST=G...            # comma-separated receivers
openminion setup --provider gemini --model gemini-3.1-flash-lite --no-chat
export GEMINI_API_KEY=...                 # your own key
python app.py "Pay 1 XLM to the allowlisted receiver with memo demo"
python app.py "Pay 50 XLM to the allowlisted receiver"   # watch it refuse
```

Any OpenMinion-supported provider works. `--auto-approve yes|no`
answers the approval prompt for CI or a recorded demo.

### Dashboard (no model needed)

```bash
export PAYGUARD_SENDER_SECRET=S...        # testnet only
export PAYGUARD_ALLOWLIST=G...
python dashboard.py                       # http://127.0.0.1:8765
```

Localhost only, stdlib `http.server`, no extra dependencies. Quote
and invoice verification are read-only; payments require ticking an
explicit confirmation box and still pass allowlist/limit policy
server-side. Secrets never reach the page.

## Demo

Demo video (2:01): [payguard-demo-animated.mp4](payguard-demo-animated.mp4)
— a payment that succeeds on testnet, then two payments the
guardrails refuse (over-limit and non-allowlist).

## Tests

```bash
python -m pytest tests/ -q
```

Policy checks are deterministic, so tests run without a model or
network.

## Building blocks tested

See [BUILDING_BLOCKS.md](BUILDING_BLOCKS.md) — including a Gemini
thought-signature gap with zero prior issues in the OpenMinion repo
(checked 13 Dec 2026), and honest notes on which rough edges were
already reported upstream before we hit them.

## Safety

Testnet only. The sender secret is read from the environment, never
printed, logged, or sent to the model. Do not point this at mainnet
funds without a real key-management design.

## License

MIT — see [LICENSE](LICENSE).
