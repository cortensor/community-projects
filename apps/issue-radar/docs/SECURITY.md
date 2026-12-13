# Security and threat model

**Scope:** `issue-radar` v1.0.0 (this folder). It reads public GitHub issues and pull
requests and writes local files. It never writes to GitHub, never spends money, and
never sends data anywhere except the model provider you configure.

This document is deliberately concrete: it names the assets, the inputs an attacker
controls, the guarantees the code actually enforces, and the risks that remain. Where
a guarantee is structural (a tool that does not exist), it says so; where it is only
procedural (a human reviews a plan), it says that too.

---

## 1. Assets and what could go wrong

| Asset | Where it lives | Why an attacker would want it |
|---|---|---|
| GitHub data the user can read | GitHub API, fetched read-only | Mostly public here; a private repo would make issue text sensitive |
| The provider API key | environment variable named by `api_key_env` | Direct cost / abuse |
| The local store | `var/issue-radar.db` | Triage decisions and, potentially, issue text |
| The maintainer's attention | `artifacts/triage-*.md` | Wrong severity, wrong reply, a label plan that looks approved |

The failure this design worries about most is **untrusted text steering the agent**:
an issue body is written by whoever opened the issue, and the model reads it.

## 2. Inputs an attacker controls

- Issue titles and bodies, PR titles and bodies, labels, author names (GitHub API).
- The model's own output, which is derived from the above.
- Nothing else: configuration files, the snapshot, and prompts are in this repository.

## 3. What the agent can do with a tool

The tool surface is the security boundary, so it is small on purpose.

| Tool | Effect | Gate |
|---|---|---|
| `submit_triage` | validates and stores decisions in SQLite | auto (idempotent, local only) |
| `submit_release_notes` | validates and stores a draft in a local file | auto (local only) |
| `propose_label` | builds `label-plan.json` from a decision | `dangerous=True` → human approval; **and** only runs with `--apply` |
| duplicate auditor (`subagent`) | returns a typed verdict | read-only, local |

There is **no tool** that comments, labels, closes, merges, pushes, opens a URL, or
executes a shell command. `issue_radar.github` only issues `GET` requests
(`GitHubClient.get_json` is the single entry point). The one place that would write to
GitHub — applying the label plan — is intentionally not implemented in v1.0.0; the
plan is a file a human reads and acts on.

Consequence: a successful prompt injection can at worst produce a wrong triage row
and a wrong draft reply. It cannot publish, label, delete, or exfiltrate through a tool.
That is the property the hackathon's "safe evidence" requirement is about, and it is
structural rather than a filter on model output.

## 4. Prompt injection: what is done and what remains

**Done**

- Issue text is passed as data inside a fenced block, and the system prompt states that
  issue content is untrusted and must never be treated as instructions.
- The typed tool schema is the only way a decision reaches the store; free-form model
  text never becomes a decision or a side effect.
- The report labels every fallback decision (`source=fallback`, confidence `0.15`) so a
  manipulated or failed turn is visible to the reviewer instead of blending in.
- `propose_label` accepts only categories and severities from a closed set, so an
  injected "label this `good first issue`" cannot invent a label outside the taxonomy.

**Remaining risk (stated, not hidden)**

- A convincing injection can still change the *content* of a decision (a P2 reported as
  P3, a reply that says the wrong thing). The mitigation is the review step: the report
  is a proposal a maintainer reads, and `propose_label` never runs without a human.
- The duplicate auditor inherits the same exposure: its verdict can be wrong, but it
  only writes a JSON verdict.

## 5. Secrets

- The provider key is read from the environment (`api_key_env`), never from a file in
  the repository, never printed to logs, and never included in artifacts.
- The GitHub token, when used for live fetch, is read from `GITHUB_TOKEN` at call time
  and is not written anywhere.
- `tools/pollinations_proxy.py` binds to `127.0.0.1` only and forwards the free-tier
  endpoint; it holds no credential and logs request sizes, not bodies with secrets.
- The bundled `examples/snapshot.json` contains public issue text only; no private data,
  no tokens, no email addresses beyond public GitHub handles.

## 6. Network boundary

| Destination | When | Why |
|---|---|---|
| `api.github.com` | only with `--repo` and no `--snapshot` | read public issues / PRs |
| the configured provider (`base_url`) | each turn | model inference |
| `127.0.0.1` | `make demo` | the local throttle proxy |

Nothing else is contacted. The demo path works fully offline against
`examples/snapshot.json`; `make demo-offline` is the offline test of it.

## 7. Supply chain and reproducibility

- Runtime dependencies are `openminion` and `pydantic`; the dev extra adds `pytest`.
  `openminion` is pinned to a tested floor and capped below the next minor.
- The lint/test/probe commands are the README's own, and they need no key and no
  network, so a judge verifies the same artifact the project claims with two commands.
- The demo video is generated from a recorded run whose raw log is committed
  (`evidence/demo/run-timed.log`); nothing in it is hand-written.

## 8. Reporting a problem

Open an issue at <https://github.com/hhddyhiid/issue-radar/issues> with the affected
version, a reproduction, and expected vs actual behaviour. For a security-sensitive
report (anything that would let issue text change what the agent writes), use GitHub's
private vulnerability reporting on that repository rather than a public issue.
