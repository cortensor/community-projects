# Release

v0.2.5, MIT, pinned to `openminion==0.1.27`. Releases carry an attested wheel: `gh attestation verify andal-0.2.5-py3-none-any.whl -R PugarHuda/andal`.

Install:

    uv pip install -e .

or, with no clone of the code:

    uvx --python 3.12 --from https://github.com/PugarHuda/andal/releases/download/v0.2.5/andal-0.2.5-py3-none-any.whl andal demo

Entry point: `andal` (subcommands: gateway, setup, bench, report, doctor [--apply], lint, replay [--strict], fuzz [--corpus], verify-ledger [--anchor, --check-anchors], top, otel, explain, card, demo).

Container: `docker build -t andal .` then `docker run -p 8787:8787 -e ANDAL_GATEWAY_KEY=... -e CORTENSOR_API_KEY=... andal`.

Submission tags: `submission` (as submitted), `submission-2` (v0.2.3), `submission-3` (v0.2.4), `submission-4` (v0.2.5, the final code; later commits on master change documentation only). What changed between them, and why, is in `evidence/QA.md`.
