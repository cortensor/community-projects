# Architecture

Promise Ledger separates deterministic domain invariants from OpenMinion runtime orchestration so that every commitment decision is auditable and reproducible.

```mermaid
flowchart LR
    A["Weekly Notes (YAML + Markdown)"] --> B["extract.py: Agent(output_type=Changeset)"]
    B --> C["grounding.py: Verbatim Quote + Date Check"]
    C --> D["reconcile.py: Accept / Reject / Needs Human"]
    D --> E["Human Plan Approval"]
    E --> F["store.py: Event-Sourced SQLite Ledger"]
    F --> G["board.py: Deterministic --as-of Board"]
    F --> H["memory_mirror.py: OpenMinion MemoryService Projection"]
    H --> I["handover: Export -> Import (Rebuild from Ledger on FK Crash)"]
    H --> J["attribution.py: 3-Layer Check (Ledger vs Store vs Context vs Model)"]
    G --> K["nudge.py: @tool(dangerous=True) write_nudge -> outbox/"]
```

## Module Boundaries

- **Pure domain modules (zero OpenMinion imports):** `models.py`, `notes.py`, `grounding.py`, `reconcile.py`, `board.py`, `report.py`, `store.py`.
- **Single runtime factory:** `runtime.py` is the only module constructing `APIRuntime` and `Agent`, enforcing explicit `timeout_seconds`, isolated `.pl-data/<preset>/` roots, fresh `session_id` per turn, and tool lockdown.
- **Single internal memory adapter:** `memory_mirror.py` is the only module importing `openminion.modules.memory`, pinned to `openminion==0.1.27`.
- **Single provider preset writer:** `presets.py` scopes overrides strictly to `model_connections[].provider_config_overrides` so global `providers.openai` is never modified.
