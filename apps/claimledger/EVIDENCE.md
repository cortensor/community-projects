# Evidence

Verification date: 2026-12-08 UTC. Commands were run from the repository root with the project virtual environment active unless stated otherwise.

## Offline test suite

```bash
python -m pytest -q
```

Measured result:

```text
33 passed in 45.87s
exit code: 0
```

The tests use deterministic local fixtures and a scripted loopback provider. They do not call external providers or require API keys. SDK-boundary tests exercise `Agent.run()`, `approval_callback`, the decorated `persist_audit` tool, artifact reloading, and bounded retry behavior.

## Renderer verification

Line counts after the split:

| File | Lines |
|---|---:|
| `scripts/demo-video/drawing.py` | 115 |
| `scripts/demo-video/encode_video.py` | 76 |
| `scripts/demo-video/extract_frames.py` | 55 |
| `scripts/demo-video/measure_narration.py` | 34 |
| `scripts/demo-video/narration.py` | 90 |
| `scripts/demo-video/render_slides.py` | 90 |
| `scripts/demo-video/slides.py` | 233 |
| `scripts/demo-video/story.py` | 257 |
| `scripts/demo-video/update_timings.py` | 36 |

All Python files in `claim_ledger/`, `tests/`, and `scripts/demo-video/` were also checked. The largest was `tests/test_agent_sdk_boundary.py` at 284 lines. Every source file is below 300 lines.

Each slide was rendered into a temporary directory with the refactored `render_slide()` and compared with its reference PNG in `artifacts/demo-frames/`:

```text
method: Pillow RGBA ImageChops.difference, same dimensions, zero difference bounding box
result: 10/10 pixel-identical
```

PNG byte hashes can differ because PNG encoding and compression metadata are not pixel content. The verification therefore compares decoded pixels rather than claiming byte identity.

## Video metadata

```bash
ffprobe -v error \
  -show_entries format=duration,size:stream=codec_name,width,height,sample_rate,channels \
  -of json artifacts/claimledger-demo.mp4
```

Measured result:

| Field | Value |
|---|---|
| Duration | 222.166667 seconds |
| Size | 15,281,547 bytes |
| Video | H.264, 1920 x 1080 |
| Audio | AAC, 48,000 Hz, mono |

The duration is within the required 1–5 minute range.

## Verified live artifacts

Live mode used `openminion==0.1.25` and `deepseek-v4.1-flash-free` through an operator-controlled OpenAI-compatible gateway. Credentials and the gateway configuration are not included. The live smoke test was not repeated during submission packaging.

### Numeric mismatch

Artifact: `evidence/verified/numeric.json`

```text
audit_id: audit-673a9a896cdb4c179d90e76cfb3c5b52
created_at: 2026-12-08T05:10:04.042756+00:00
claim: The trial enrolled 240 participants.
status: contradicted
confidence: 0.7
evidence: SRC1:S001
signal: numeric_mismatch
evidence_mode: live
model_run: true
```

### Lexical support

Artifact: `evidence/verified/symptom.json`

```text
audit_id: audit-4fce161b33e949b1933943e4f6b6394f
created_at: 2026-12-08T05:11:05.665803+00:00
claim: The treatment reduced symptoms in the enrolled group.
status: supported
confidence: 1.0
evidence: SRC1:S002
signal: lexical Jaccard overlap 1.0000, threshold 0.55
evidence_mode: live
model_run: true
```

### Linked counterevidence review

Artifact: `evidence/verified/review.json`

```text
audit_id: audit-67ddd90e5d5841ab93657342b52c7041
created_at: 2026-12-08T05:12:10.116829+00:00
parent_audit_id: audit-4fce161b33e949b1933943e4f6b6394f
claim: The treatment reduced symptoms in the enrolled group.
status: contradicted
confidence: 0.7
evidence: SRC2:S001
signal: negation_mismatch
evidence_mode: live
model_run: true
```

The portable evidence copies replace machine-specific absolute source paths with repository-relative fixture paths. Source text and `content_sha256` values are unchanged.

## Source hashes

| Fixture | SHA-256 |
|---|---|
| `fixtures/live/evidence.txt` | `cabab79ef6ddcc53c3c2e4db7119fe64b77b5264217d63f9065c35e86661ecb6` |
| `fixtures/live/symptom_counterevidence.txt` | `5b1b8d8e1f05a92235d3082c331a3d6cdf7ca39cdab1a9035abfe1e3b7c94d0e` |

## Offline demo results

`python -m claim_ledger demo --approve` produced the following recorded results:

| Claim | Status | Confidence | Evidence |
|---|---|---:|---|
| The trial enrolled 240 participants. | contradicted | 0.7 | `SRC1:S001` |
| The treatment reduced symptoms. | supported | 0.6 | `SRC1:S002` |
| The therapy works for every diagnosed patient. | uncertain | 0.0 | `SRC1:S003` |

The summary records `evidence_mode: replay` and `model_run: false`.

## Checks not claimed

- No external fact-checking or medical validation was performed.
- No live provider response body is published.
- No benchmark against other verifiers was performed.
- No upstream issue or vendor response is claimed.
