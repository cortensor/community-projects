# SDK workflow

1. Install the source project's pinned dependency: `openminion==0.1.25`.
2. Configure a real provider using OpenMinion's documented setup flow; keep credentials in environment variables or an external secret file.
3. Start the AgentLimit FastAPI backend with its Docker runtime available.
4. `backend/scripts/demo_openminion_governed.py` constructs an OpenMinion `Agent` with four tools, runs one turn with a bounded timeout, and surfaces `ProviderError` / `TurnTimeoutError`.
5. The tools call AgentLimit's existing HTTP API. The workload is limited to `useful_work`, then polled to a terminal state and checked through the signed evidence endpoint.

Trust boundary: AgentLimit governs the requested workload, Docker runtime, intervention, termination, and evidence. It does not govern the model's internal inference or provider request.
