# Release

v0.2.0, MIT, pinned to `openminion==0.1.27`.

Install:

    uv pip install -e .

Entry point: `andal` (subcommands: gateway, setup, bench, report, doctor [--apply], lint, replay, fuzz [--corpus], verify-ledger [--anchor], top, otel, demo).

Container: `docker build -t andal .` then `docker run -p 8787:8787 -e ANDAL_GATEWAY_KEY=... -e CORTENSOR_API_KEY=... andal`.
