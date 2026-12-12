#!/usr/bin/env python3
"""One-command Runbook Sentinel demo exercising OpenMinion 0.1.26 end-to-end."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from runbook_sentinel import RunbookSentinel, write_agents_config
from runbook_sentinel.mock_gateway import LocalWireMockServer


def _seed_sample_repo(root: Path) -> tuple[Path, Path]:
    repo = root / "sample-service"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "tests").mkdir(exist_ok=True)

    (repo / "src" / "service.py").write_text(
        'import os\n\ndef endpoint() -> str:\n    return os.getenv("CORTENSOR_ENDPOINT", "http://127.0.0.1:8080")\n',
        encoding="utf-8",
    )
    (repo / ".env.example").write_text(
        "CORTENSOR_API_KEY=\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text(
        "# Sample Service\n\n## Quickstart\n\n```bash\npython scripts/deploy_node.py --verify\npytest tests/test_smoke.py\n```\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_smoke.py").write_text(
        "def test_ok():\n    assert True\n",
        encoding="utf-8",
    )
    (repo / ".openminion").mkdir(exist_ok=True)
    (repo / ".openminion" / "agents.json").write_text(
        json.dumps(
            {
                "default_agent": "default",
                "agents": {"default": {"provider": "cortensor", "model": "wrong-agent-level-model"}},
                "providers": {"cortensor": {"model": "gpt-oss-20b", "timeout_seconds": 60}},
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "demo@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Demo Builder"], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-q", "-m", "hotfix: quick workaround before release"],
        check=True,
    )

    ci_log = repo / "ci.log"
    ci_log.write_text(
        "\n".join(
            [
                "Running pytest...",
                '  File "tests/test_smoke.py", line 4, in test_gateway_auth',
                "FAILED tests/test_smoke.py::test_gateway_auth - AssertionError: expected 200 got 502",
                "ProviderError: HTTP 502 router_v4_correlation_mismatch",
                "DEBUG header Authorization: Bearer demo_redacted_token_1234567890",
            ]
        ),
        encoding="utf-8",
    )
    return repo, ci_log


def main() -> int:
    parser = argparse.ArgumentParser(description="Runbook Sentinel 1-command demo")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use a real provider configured via --config or .env instead of the local wire server.",
    )
    parser.add_argument("--config", default=os.getenv("OPENMINION_CONFIG"), help="Explicit agents.json for --live")
    parser.add_argument(
        "--provider",
        default=os.getenv("RUNBOOK_SENTINEL_PROVIDER", "cortensor-portal"),
        help="Provider preset when --live is used without --config",
    )
    parser.add_argument("--model", default=os.getenv("RUNBOOK_SENTINEL_MODEL") or None)
    args = parser.parse_args()

    print("=" * 72)
    print("Runbook Sentinel — OpenMinion 0.1.26 DevOps Triage & Runbook Demo")
    print("=" * 72)

    with tempfile.TemporaryDirectory(prefix="runbook_sentinel_demo_") as tmp:
        tmp_path = Path(tmp)
        repo, ci_log = _seed_sample_repo(tmp_path)
        print(f"[1/6] Seeded sample Git repo & CI log at: {repo}")

        if args.live:
            config_path = (
                Path(args.config).expanduser().resolve()
                if args.config
                else write_agents_config(
                    tmp_path / "agents.json",
                    provider=args.provider,
                    model=args.model,
                    storage_path=tmp_path / "openminion_state.db",
                )
            )
            server_ctx = None
            print(f"[2/6] Live mode enabled using config: {config_path}")
        else:
            server_ctx = LocalWireMockServer(inject_ungrounded_once=False)
            server_ctx.start()
            os.environ.setdefault("OPENAI_API_KEY", "local-wire-demo-key")
            config_path = write_agents_config(
                tmp_path / "agents.json",
                provider="openai",
                model="local-wire-demo",
                base_url=server_ctx.base_url,
                api_key_env="OPENAI_API_KEY",
                timeout_seconds=30,
                storage_path=tmp_path / "openminion_state.db",
            )
            print(
                f"[2/6] Started local OpenAI-compatible wire server at {server_ctx.base_url} "
                "(testing ungrounded-draft recovery + real OpenMinion HTTP transport)"
            )

        try:
            with RunbookSentinel(
                config_path=config_path,
                home_root=tmp_path / "om_home",
                data_root=tmp_path / "om_data",
                db_path=tmp_path / "app.db",
            ) as sentinel:
                # Demonstrate Deny Gate first
                print("[3/6] Running Stage A (Approval Gate DENY check)...")
                denied = sentinel.run_triage(
                    repo_path=repo,
                    ci_log_path=ci_log,
                    output_dir=tmp_path / "out_denied",
                    request_id="demo-deny-1",
                    session_id="demo-session-deny",
                    approval_callback=lambda tool_name, _args, _aid: print(
                        f"      -> Operator DENIED dangerous tool `{tool_name}`"
                    )
                    or False,
                    run_followup_stream=False,
                    save_memory_bundle=False,
                )
                print(
                    f"      Verdict={denied.report.verdict}, write_approved={denied.write_approved}, "
                    f"evidence={denied.evidence_count}"
                )

                # Arm one-shot ungrounded draft injection for Stage B recovery demo
                if server_ctx is not None:
                    server_ctx.state.inject_ungrounded_once = True

                # Demonstrate Full Approved Run + Subagent + Grounding Recovery + Stream + MemoryBundle
                print("[4/6] Running Stage B (Full OpenMinion Triage + Subagent + Approval ALLOW)...")
                outcome = sentinel.run_triage(
                    repo_path=repo,
                    ci_log_path=ci_log,
                    output_dir=tmp_path / "out_approved",
                    request_id="demo-allow-1",
                    session_id="demo-session-allow",
                    approval_callback=lambda tool_name, _args, aid: print(
                        f"      -> Operator APPROVED dangerous tool `{tool_name}` (approval_id={aid})"
                    )
                    or True,
                    run_followup_stream=True,
                    save_memory_bundle=True,
                )

            print("[5/6] OpenMinion SDK Execution Summary:")
            print(f"      session_id          : {outcome.session_id}")
            print(f"      run_id              : {outcome.run_id}")
            print(f"      verdict             : {outcome.report.verdict}")
            print(f"      verified_by_subagent: {outcome.report.verified_by_subagent}")
            print(f"      grounded            : {outcome.report.grounded}")
            print(f"      grounding_recovered : {outcome.grounding_reasons}")
            print(f"      evidence_ids        : {outcome.evidence_ids}")
            print(f"      write_approved      : {outcome.write_approved}")
            print(f"      report_path         : {outcome.report_path}")
            print(f"      stream_chunk_kinds  : {outcome.followup_chunks}")
            print(f"      memory_bundle_path  : {outcome.memory_bundle_path}")
            print(f"      stats               : {outcome.stats}")
            print("\n[6/6] Generated Remediation Report:\n")
            print(outcome.markdown_report)
        finally:
            if server_ctx is not None:
                server_ctx.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
