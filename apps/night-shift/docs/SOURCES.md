# Cortensor Public Data Sources

Every endpoint listed below was verified live on 2026-12-02 and recorded into `fixtures/` with request URL and UTC timestamp.

## 1. Blockscout Explorer (`explorer.cortensor.network`)

- `GET https://explorer.cortensor.network/api/v2/stats`
  - Purpose: chain throughput, average block time, gas prices, total blocks, daily transaction volume.
  - Fixture: `fixtures/explorer_stats.json`
  - Example response excerpt:
```json
{
  "average_block_time": 5936.0,
  "gas_prices": { "slow": 0.29, "average": 0.29, "fast": 0.29 },
  "total_blocks": "3119512",
  "total_transactions": "6246874",
  "transactions_today": "37566"
}
```

- `GET https://explorer.cortensor.network/api/v2/blocks`
  - Purpose: latest block height, transactions per block, gas used.
  - Fixture: `fixtures/explorer_blocks.json`
  - Example response excerpt:
```json
{
  "items": [
    {
      "height": 3120053,
      "transactions_count": 2,
      "gas_used": "107581",
      "timestamp": "2026-12-02T17:54:50.000000Z"
    }
  ]
}
```

## 2. Cortensor Dashboard Backend (`db-be-mainnet1.cortensor.network`)

Discovered in `https://dashboard.cortensor.network/static/js/main.442a535d.js`. Note: `/network-stats` (~38 MB), `/session-count` (~5.4 MB), and `/session-tasks-count` (~6.6 MB) return full historical timeseries without pagination, so the 15-minute collector polls the compact endpoints below to avoid multi-megabyte bandwidth spikes on every tick.

- `GET https://db-be-mainnet1.cortensor.network/active-nodes-count`
  - Purpose: active miner/node counts across rolling minute windows (`5`, `10`, `15`, `30`, `60`, `180`, `360`, `720`, `1440`).
  - Fixture: `fixtures/dashboard_active_nodes_count.json`
  - Example response:
```json
{ "5": 19, "10": 19, "15": 19, "30": 19, "60": 19, "180": 19, "360": 19, "720": 19, "1440": 19 }
```

- `GET https://db-be-mainnet1.cortensor.network/active-nodes-stats`
  - Purpose: active node count timeseries keyed by UNIX timestamp.
  - Fixture: `fixtures/dashboard_active_nodes_stats.json`

- `GET https://db-be-mainnet1.cortensor.network/all-node-version-summary`
  - Purpose: total registered nodes (`metadata.totalNodes`), query latency, and node software versions (`latestVersion`).
  - Fixture: `fixtures/dashboard_node_versions.json`
  - Example response excerpt:
```json
{
  "metadata": { "generated": 1796234106, "totalNodes": 36, "queryTime": 1.154280185699463 }
}
```

- Additional discovered dashboard endpoints (recorded in `fixtures/` for reference and used by `/watch`):
  - `GET https://db-be-mainnet1.cortensor.network/leaderboard` — HTTP 200 (`39,476` bytes verified live on `2026-12-03`). Returns miner/node rows (`node_id`, `miner`, `ping_counter`, `last_active`, `precommitCounter`, `commitCounter`), joined with `/all-node-version-summary` (`nodes.<address>.{nodeId, latestVersion, lastReportTime}`) to power per-node `/watch` and `/status` alerts.
  - `GET https://db-be-mainnet1.cortensor.network/stats/node/{address}` — legacy devnet5 per-node endpoint tested live on `2026-12-03` (`0x90cc704E943d5f80e0375357B77cfdf9dE27515b`): returns **HTTP 404** on `db-be-mainnet1`. Public per-node directory lookups therefore join `/all-node-version-summary` + `/leaderboard`.
  - `GET https://db-be-mainnet1.cortensor.network/network-stats` (full historical points/counters timeseries)
  - `GET https://db-be-mainnet1.cortensor.network/session-count`
  - `GET https://db-be-mainnet1.cortensor.network/session-tasks-count`

## 3. Cortensor Portal Gateway (`api.cortensor.app`)

- `GET https://api.cortensor.app/health`
  - Purpose: hosted Portal service health, maintenance mode, tracked router sessions, and per-model pool capacity (`gemma4`, `oss-20b`, `oss-120b`, `qwen`).
  - Fixture: `fixtures/portal_health.json`
  - Example response excerpt:
```json
{
  "status": "ok",
  "service": "cortensor-api-gateway",
  "maintenance_mode": "off",
  "router_capacity": { "tracked_session_count": 11 },
  "models": [
    { "alias": "gemma4", "session_count": 4, "capacity_state": "active_capacity" },
    { "alias": "oss-120b", "session_count": 0, "capacity_state": "no_pinned_capacity" },
    { "alias": "oss-20b", "session_count": 5, "capacity_state": "active_capacity" },
    { "alias": "qwen", "session_count": 2, "capacity_state": "active_capacity" }
  ]
}
```
