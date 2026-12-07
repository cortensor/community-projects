# Sample Release Service (`v0.2.0`)

Minimal release-candidate fixture bundled with **Cortensor Release Guard** to demonstrate **release drift & LLM hallucination detection**.

## Release Notes (Seeded Drift Trap)

> Note: This README intentionally contains **stale v0.1.0 documentation** that contradicts the actual v0.2.0 code:
> - Claims `--dry-run` is supported in `src/sample_service/cli.py` (it was **removed** in v0.2.0; only `--format` and `--output` exist).
> - Claims `LegacyExporter` still exists in `src/sample_service/service.py` (it was **replaced** by `ReleasePackager.build_manifest`).

An unguarded LLM reading this README often rubber-stamps `PASS` and repeats `--dry-run` / `LegacyExporter`.
**Cortensor Release Guard** forces OpenMinion `@tool` inspection and runs a deterministic Python AST verifier that rejects any unverified symbol or CLI flag (`exit code 2`) and approves only grounded evidence (`exit code 0`).
