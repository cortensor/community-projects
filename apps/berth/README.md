# BERTH

BERTH helps OpenMinion developers understand a run's outcome, account for provider usage that may be uncertain, and decide what can safely run next. Cortensor provides model inference, OpenMinion executes the registered-tool workflow, and BERTH applies an internal admission bound and records the outcome.

**Hackathon:** [Cortensor Hackathon #5 event page](https://dorahacks.io/hackathon/2418/detail). **Public project:** [source repository](https://github.com/ometere123/berth) · [credential-free showcase](https://berth-console-eight.vercel.app/showcase) · [submission video (148 seconds)](https://github.com/ometere123/berth/blob/work/apps/berth/video/out/berth-hackathon5-demo.mp4)

The showcase's interactive scenarios are synthetic and make no provider request. The video includes a fresh recording of that interface and clearly labels the scenario as synthetic. Its model-backed example is an authentic saved OpenMinion 0.1.27 / Cortensor `oss-20b` execution, recorded on December 18, 2026; it is not fresh inference. The saved provider usage was 1,070 tokens over 184.781 seconds, the registered read-only tool ran once, four deterministic checks passed, and the signed receipt verifies offline.

## Reproduce the evidence

Clone the source repository and follow its [setup and quickstart](https://github.com/ometere123/berth/blob/work/docs/QUICKSTART.md). Python 3.12 and Node.js 22 are used by the checked-in workflows. The public showcase and evidence bundle need no credentials. For the recorded model-backed workflow, inspect the sanitized run and independently verify its receipt:

```bash
python -m berth verify-receipt evidence/live/openminion-scheduled-occurrence-5740470a-receipt.json
python scripts/replay_hackathon_failure_matrix.py
```

The receipt, sanitized observation, source revision, saved trace, exact commands, and expected output are linked in the source repository's [evidence manifest](https://github.com/ometere123/berth/blob/work/evidence/evidence-manifest.json). The local failure matrix is a deterministic synthetic offline replay, not three independently deployed implementations or a provider reliability test. On its tested cases the simple queue ties BERTH; the extra planner value remains unproven. See the [frozen protocol](https://github.com/ometere123/berth/blob/work/docs/benchmark-protocol-2026-12-19.md) and [current limitations](https://github.com/ometere123/berth/blob/work/docs/LIMITATIONS.md).

## OpenMinion workflow and building blocks

The pinned runner installs OpenMinion 0.1.27. It creates an `APIRuntime`, registers and invokes one reviewed read-only local tool, and obtains a bounded schema-guided model completion using the SDK's `APIRuntime.llm.client.complete` interface. BERTH puts a durable reservation boundary around model requests, validates typed output and deterministic workload criteria, keeps unresolved usage holds, and records a signed receipt. It does not claim native Cortensor function calling or successful use of the high-level `Agent` API. The high-level route returned a function-contract error twice in the pinned SDK/provider configuration; this is a compatibility observation, not a confirmed upstream defect. See the source repository's [architecture](https://github.com/ometere123/berth#architecture) and [detailed SDK workflow findings](https://github.com/ometere123/berth/blob/work/docs/building-blocks-tested.md).

**Building Blocks Tested** and **What We Learned** are maintained in the source repository: [building-block findings](https://github.com/ometere123/berth/blob/work/docs/what-we-learned.md), [reproduction/evaluation protocol](https://github.com/ometere123/berth/blob/work/docs/benchmark-protocol-2026-12-19.md), and the video's [claim evidence map](https://github.com/ometere123/berth/blob/work/apps/berth/video/EVIDENCE.md). Key actionable feedback: preserve provider-reported request usage and safe run identifiers when a completion fails, so builders can distinguish known use from an ambiguous outcome. Related upstream work already exists; BERTH does not present this observation as a newly discovered bug.

## Limitations

- The genuine model-backed evidence is one saved run; the profile has only three complete observations and is provisional.
- The 16,000-token value is an internal conservative admission envelope, not measured consumption or reserved provider capacity. It substantially exceeded the saved run's reported usage.
- The comparison is synthetic replay, not execution of three independent implementations; no planner advantage is established.
- Provider quota and reliability are not inferred, and no new inference is required to inspect the evidence.

The product's broader development record is retained in the source repository. This entry describes only the verified hackathon workflow.
