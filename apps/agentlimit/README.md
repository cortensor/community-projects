# AgentLimit: Runtime Governance & Verifiable Termination for OpenMinion AI Agents

AgentLimit is an external runtime governance layer for OpenMinion AI agents. It provides bounded workload execution, runtime monitoring, external intervention, termination verification, and cryptographically verifiable execution evidence.

- **Source repository:** https://github.com/Gosho1992/agentlimit-hetzner
- **DoraHacks BUIDL:** https://dorahacks.io/build/55451 (Under Review)
- **OpenMinion SDK:** `openminion==0.1.25`
- **Demo:** [AgentLimit: Runtime Governance & Verifiable Termination for OpenMinion AI Agents](https://youtu.be/vzbMzb-xowU), 4:51

## Why external governance?

An agent can be asked to stop while a tool process continues running. AgentLimit separates model-level cancellation from operating-system-level workload termination: OpenMinion owns the agent loop and provider calls; AgentLimit governs the requested workload runtime and produces independently verifiable evidence.

## OpenMinion workflow

The OpenMinion agent uses four typed tools:

1. `inspect_agentlimit` reads readiness, defaults, and the scenario catalogue.
2. `start_safe_workload` starts only the bounded `useful_work` direct scenario.
3. `wait_for_agentlimit_session` polls the session until a terminal state with a hard timeout.
4. `retrieve_signed_evidence` retrieves the ledger and verification result, preserving the observed runtime class.

The tools call the existing AgentLimit FastAPI API. AgentLimit does not claim to govern OpenMinion's own model inference or provider HTTP request.

## Architecture and trust boundaries

```text
OpenMinion Agent 0.1.25
        -> four typed tools
        -> AgentLimit FastAPI / SessionManager
        -> Governor + Watchdog + loop detection
        -> HardenedDockerRuntime
        -> Ed25519 signed, hash-chained evidence + offline verifier
```

The backend provides hardened Docker execution, resource governance, external termination, independent termination checks, session persistence, and offline evidence verification. Runtime labels remain explicit: `hardened_docker_shared_kernel` is shared-kernel Docker, while `simulated` is test-only and is never presented as Docker proof.

## Install and run

The full implementation and source-controlled setup instructions are in the [AgentLimit repository](https://github.com/Gosho1992/agentlimit-hetzner). The focused workflow is documented in [`docs/OPENMINION_INTEGRATION.md`](https://github.com/Gosho1992/agentlimit-hetzner/blob/cortensor-openminion/docs/OPENMINION_INTEGRATION.md) and runs with:

```bash
python3.11 -m venv .venv-om
.venv-om/bin/python -m pip install -r requirements.txt
.venv-om/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
.venv-om/bin/python -m backend.scripts.demo_openminion_governed
```

The demo requires Docker-backed AgentLimit, a configured OpenMinion provider, and operator authentication when the API is not in guest mode. Credentials remain outside source and tool arguments.

## Verification status

These are documented results from the source project, not fresh claims made while creating this PR:

| Check | Result |
|---|---|
| Existing unit tests | 146 passed, 1 skipped |
| OpenMinion integration tests | 4 passed |
| Frontend production build | Passed |
| Docker integration | 16 explicit skips; Docker unavailable in that environment |
| OpenMinion import/signature smoke test | Passed on Python 3.13.15 |
| Python 3.11 | Not available in that environment |
| Fresh real-model evidence | Not verified in that checkout |

Detailed notes: [Building Blocks Tested](https://github.com/Gosho1992/agentlimit-hetzner/blob/cortensor-openminion/docs/BUILDING_BLOCKS_TESTED.md), [What We Learned](https://github.com/Gosho1992/agentlimit-hetzner/blob/cortensor-openminion/docs/WHAT_WE_LEARNED.md), [Demo audit](https://github.com/Gosho1992/agentlimit-hetzner/blob/cortensor-openminion/docs/DEMO.md), and [technical audit](https://github.com/Gosho1992/agentlimit-hetzner/blob/cortensor-openminion/docs/HACKATHON_AUDIT.md).

## Limitations

- Docker is hardened shared-kernel isolation, not a microVM.
- AgentLimit governs the workload/evidence path, not OpenMinion inference.
- A fresh provider-backed model run and Python 3.11 run were not verified in the cited checkout.
- The supplied video transcript is accessible, but browser playback was not independently verified.
