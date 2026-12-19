# What We Learned

See the detailed source note: [docs/WHAT_WE_LEARNED.md](https://github.com/Gosho1992/agentlimit-hetzner/blob/cortensor-openminion/docs/WHAT_WE_LEARNED.md).

- The documented OpenMinion 0.1.25 public import contract was sufficient for a narrow, auditable tool workflow.
- Keeping the useful-work allowlist and polling bounds in the application layer prevents the model from receiving arbitrary shell, path, Docker, or secret-bearing tools.
- SDK cancellation and workload termination are different controls; the integration reports that boundary instead of implying inference governance.
- A no-network compatibility smoke test is useful for CI, but it cannot substitute for a real provider-backed model run.
- No new OpenMinion defect is claimed here. The cited checkout did not provide a fresh model-backed run or Python 3.11 environment.
