# lexwatch: status

- **Version:** `v0.1.0`
- **Status:** active, verified on `openminion==0.1.27` (CPython 3.12)
- **License:** MIT
- **Maintainer:** `@lavinialencar`
- **Hackathon:** Cortensor Hackathon #5 (OpenMinion 0.1 Python SDK)

## Works today

- Deterministic pass over 561 citations from 46 guides: 682 article checks against 105 official URLs, 20 flags. Offline, no key.
- OpenMinion agent with 3 tools (`READ_ONLY` x2, `WRITE_SAFE` x1 behind `approval_callback`), one fresh session per flag, retries only on refusals before any tool call, never on rate limits.
- Real pass on 17 Dec 2026: 1 outdated guide step (EC 142/2026), 1 upcoming (LC 238/2026, effects from 2028), 2 check, 15 still correct.
- 8 offline tests.

## Upstream

- [openminion#1247](https://github.com/openminion/openminion/issues/1247): legacy-encoded HTML loses every accented character in `web.fetch`. Confirmed by the maintainer. Fix on [`lavinialencar/openminion@fix/1247-html-meta-charset`](https://github.com/lavinialencar/openminion/tree/fix/1247-html-meta-charset), 26 new tests; upstream PR after scope approval.
- [openminion#1248](https://github.com/openminion/openminion/issues/1248): a confirmation answered "sim", "ok" or "approve" drops the pending write. Confirmed by the maintainer.

## Known limits and next steps

- Not yet run on Cortensor Portal or Gemma 4 (Gemma 4 returned 503 on 17 Dec).
- Gemini free tier: about 150 calls per full pass against 500 per model per day. A daily schedule fits; debugging days do not.
- Only planalto.gov.br federal law. State law and regulations (INSS, Receita) are next.
