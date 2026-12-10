"""Unit and integration tests for SpecDrift."""

from __future__ import annotations

import json
import shutil
import threading
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest

from specdrift.agent_runner import (
    build_deterministic_patch_proposals,
    build_runtime_config,
    run_specdrift_audit,
    select_actionable_patch,
)
from specdrift.analyzer import apply_confined_patch, compute_drift, scan_repository
from specdrift.cli import main as cli_main
from specdrift.compat_proxy import non_stream_compat_proxy
from specdrift.memory_store import diff_drift_baselines, export_drift_baseline, load_drift_baseline

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_REPO = REPO_ROOT / "examples" / "sample_cortensor_sdk"


@contextmanager
def _mock_openai_server(repo_root: Path) -> Iterator[tuple[str, list[dict]]]:
    """Local OpenAI-compatible HTTP server driving real OpenMinion tool calls, subagent, and ActionPolicy."""
    recorded: list[dict] = []

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            recorded.append(payload)
            messages = payload.get("messages") or []
            tools = payload.get("tools") or []
            tool_names = {t.get("function", {}).get("name") for t in tools if isinstance(t, dict)}
            has_tool_msg = any(m.get("role") == "tool" for m in messages)
            last_user = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")

            if len(tools) == 1 and tools[0].get("function", {}).get("name") == "submit_output":
                title = (tools[0]["function"].get("parameters") or {}).get("title", "")
                if title == "UserMessageCandidateReport":
                    args = {"session_id": "mock", "agent_id": "specdrift-primary", "items": []}
                elif title == "FreshnessContract":
                    args = {
                        "intent": "code_audit",
                        "domain": "general",
                        "time_sensitive": False,
                        "needs_live_data": False,
                        "needs_sources": False,
                        "needs_exact_date": False,
                        "answer_mode": "local_only",
                        "reason": "Local repository inspection.",
                        "confidence": 1.0,
                    }
                elif title == "FinalizationStatus":
                    args = {"status": "final_answer", "reasoning": "All requested steps completed."}
                elif title == "ClosureJudgment":
                    args = {
                        "satisfied": True,
                        "reason": "Audit and tool calls completed.",
                        "next_action": "close",
                        "final_answer": "Completed.",
                        "mutation_claimed": True,
                    }
                else:
                    args = {}
                msg = {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"call_submit_{len(recorded)}",
                            "type": "function",
                            "function": {"name": "submit_output", "arguments": json.dumps(args)},
                        }
                    ],
                }
            elif "run_drift_crosscheck" in tool_names:
                if not has_tool_msg:
                    msg = {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_crosscheck_1",
                                "type": "function",
                                "function": {
                                    "name": "run_drift_crosscheck",
                                    "arguments": json.dumps({"repo_name": repo_root.name}),
                                },
                            }
                        ],
                    }
                else:
                    snap = compute_drift(repo_root)
                    proposals = build_deterministic_patch_proposals(repo_root, snap)
                    report_obj = {
                        "repo_name": snap["repo_name"],
                        "package_version": snap["package_version"],
                        "verdict": snap["verdict"],
                        "drift_score": snap["drift_score"],
                        "summary": "Mock audit completed with dynamic patch proposal.",
                        "findings": snap["findings"],
                        "patch_proposals": proposals,
                        "checked_exports": snap["checked_exports"],
                        "checked_cli_flags": snap["checked_cli_flags"],
                    }
                    msg = {"role": "assistant", "content": json.dumps(report_obj)}
            elif "apply_doc_patch" in tool_names:
                if not has_tool_msg:
                    snap = compute_drift(repo_root)
                    proposals = build_deterministic_patch_proposals(repo_root, snap)
                    p0 = proposals[0]
                    msg = {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_patch_1",
                                "type": "function",
                                "function": {
                                    "name": "apply_doc_patch",
                                    "arguments": json.dumps(
                                        {
                                            "target_file": p0["target_file"],
                                            "find_text": p0["find_text"],
                                            "replace_text": p0["replace_text"],
                                        }
                                    ),
                                },
                            }
                        ],
                    }
                else:
                    msg = {"role": "assistant", "content": "Patch turn completed."}
            elif "Verify these deterministic findings" in str(last_user):
                msg = {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "verified_count": 1,
                            "false_positives": [],
                            "highest_risk_item": "--ghost-flag",
                            "verdict_note": "Confirmed by mock verifier.",
                        }
                    ),
                }
            else:
                msg = {"role": "assistant", "content": "Remediation summary complete."}

            resp_body = json.dumps(
                {
                    "id": "chatcmpl-mock",
                    "object": "chat.completion",
                    "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_body)))
            self.end_headers()
            self.wfile.write(resp_body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}/v1", recorded
    finally:
        server.shutdown()
        server.server_close()


def test_detects_all_four_drift_classes() -> None:
    snap = compute_drift(SAMPLE_REPO)
    assert snap["verdict"] == "DRIFT_DETECTED"
    assert snap["repo_name"] == "cortensor-router-mini"
    assert snap["package_version"] == "0.4.2"
    kinds = {f["kind"] for f in snap["findings"]}
    assert kinds == {
        "PHANTOM_EXPORT",
        "UNDOCUMENTED_EXPORT",
        "CLI_FLAG_DRIFT",
        "VERSION_MISMATCH",
    }
    symbols = {f["symbol_or_flag"] for f in snap["findings"]}
    assert "legacy_stream_tokens" in symbols
    assert "verify_poi_receipt" in symbols
    assert "--legacy-auth-mode" in symbols


def test_confined_patch_resolves_drift_to_clean(tmp_path: Path) -> None:
    work = tmp_path / "repo"
    shutil.copytree(SAMPLE_REPO, work)

    apply_confined_patch(
        work,
        "README.md",
        "# cortensor-router-mini (v0.3.9)\n\nCurrent version: `cortensor-router-mini==0.3.9`",
        "# cortensor-router-mini (v0.4.2)\n\nCurrent version: `cortensor-router-mini==0.4.2`",
    )
    apply_confined_patch(
        work,
        "README.md",
        "- `legacy_stream_tokens` — streams token deltas over WebSocket.",
        "- `verify_poi_receipt` — verifies Proof-of-Inference receipt hashes.",
    )
    apply_confined_patch(
        work,
        "README.md",
        "--legacy-auth-mode",
        "--timeout 30",
    )

    after = compute_drift(work)
    assert after["verdict"] == "CLEAN"
    assert after["drift_score"] == 0
    assert after["findings"] == []


def test_workspace_confinement_blocks_path_escape_and_code_writes(tmp_path: Path) -> None:
    work = tmp_path / "repo"
    shutil.copytree(SAMPLE_REPO, work)
    outside = tmp_path / "secret.md"
    outside.write_text("do not touch", encoding="utf-8")

    with pytest.raises(PermissionError, match="Workspace boundary violation"):
        apply_confined_patch(work, "../secret.md", "do not touch", "pwned")

    with pytest.raises(PermissionError, match="documentation files"):
        apply_confined_patch(work, "router_mini.py", "RouterClient", "HackedClient")


def test_memory_bundle_roundtrip_and_regression_diff(tmp_path: Path) -> None:
    snap = compute_drift(SAMPLE_REPO)
    bundle_file = tmp_path / "baseline.json"
    summary = export_drift_baseline(
        snap,
        bundle_file,
        model_id="ag/gemini-4-hydrogen-low",
        session_id="test-sess-01",
    )
    assert summary["item_count"] == len(snap["findings"])
    loaded = load_drift_baseline(bundle_file)
    assert loaded.metadata["repo_name"] == "cortensor-router-mini"

    diff_improved = diff_drift_baselines(loaded, [])
    assert diff_improved["status"] == "IMPROVED"
    assert len(diff_improved["resolved"]) == len(snap["findings"])

    extra = list(snap["findings"]) + [
        {"kind": "CLI_FLAG_DRIFT", "symbol_or_flag": "--ghost-flag", "doc_location": "README.md:L99"}
    ]
    diff_regressed = diff_drift_baselines(loaded, extra)
    assert diff_regressed["status"] == "REGRESSED"
    assert diff_regressed["new_regressions"] == [
        {"kind": "CLI_FLAG_DRIFT", "symbol_or_flag": "--ghost-flag", "doc_location": "README.md:L99"}
    ]


def test_dogfood_repository_scan_is_clean() -> None:
    snap = scan_repository(REPO_ROOT)
    assert snap["repo_name"] == "specdrift"
    assert snap["verdict"] == "CLEAN"
    assert snap["drift_score"] == 0
    assert snap["findings"] == []


def test_signature_drift_detection(tmp_path: Path) -> None:
    repo = tmp_path / "sig_repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text('[project]\nname = "sigpkg"\nversion = "1.0.0"\n', encoding="utf-8")
    (repo / "sigpkg.py").write_text(
        '__all__ = ["run_job"]\n\ndef run_job(target: str, retries: int = 2) -> str:\n    return target\n',
        encoding="utf-8",
    )
    (repo / "README.md").write_text(
        "# sigpkg (v1.0.0)\n\n"
        "## Public API\n- `run_job`\n\n"
        "```python\n"
        "run_job('ok', retries=1)\n"
        "run_job('bad_kw', timeout=5)\n"
        "run_job('too_many', 3, 'extra')\n"
        "run_job()\n"
        "```\n",
        encoding="utf-8",
    )
    snap = compute_drift(repo)
    sig_findings = [f for f in snap["findings"] if f["kind"] == "SIGNATURE_DRIFT"]
    assert len(sig_findings) == 3
    symbols = " | ".join(f["symbol_or_flag"] for f in sig_findings)
    assert "timeout=" in symbols
    assert "3 positional args > 2" in symbols
    assert "missing: target" in symbols


def test_compat_proxy_injects_stream_false_only_when_omitted() -> None:
    seen: list[tuple[str | None, dict]] = []

    class _EchoHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            seen.append((self.headers.get("Authorization"), body))
            out = json.dumps({"echo": body}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), _EchoHandler)
    t = threading.Thread(target=upstream.serve_forever, daemon=True)
    t.start()
    try:
        upstream_url = f"http://127.0.0.1:{upstream.server_address[1]}/v1"
        with non_stream_compat_proxy(upstream_url) as proxy_url:
            for payload in (
                {"model": "test-m", "messages": [{"role": "user", "content": "hi"}]},
                {"model": "test-m", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
            ):
                req = urllib.request.Request(
                    f"{proxy_url}/chat/completions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Authorization": "Bearer tok-123"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    assert resp.status == 200
        assert len(seen) == 2
        assert seen[0][0] == "Bearer tok-123"
        assert seen[0][1]["stream"] is False
        assert seen[1][1]["stream"] is True
    finally:
        upstream.shutdown()
        upstream.server_close()


def test_select_actionable_patch_prefers_valid_llm_proposal_and_rejects_escape(tmp_path: Path) -> None:
    repo = tmp_path / "dyn_repo"
    shutil.copytree(SAMPLE_REPO, repo)
    det = compute_drift(repo)

    llm_report = {
        "patch_proposals": [
            {
                "target_file": "../escape.md",
                "find_text": "anything",
                "replace_text": "hacked",
                "rationale": "bad path",
            },
            {
                "target_file": "README.md",
                "find_text": "# cortensor-router-mini (v0.3.9)",
                "replace_text": "# cortensor-router-mini (v0.4.2)",
                "rationale": "Sync heading version",
            },
        ]
    }
    chosen = select_actionable_patch(repo, llm_report, det)
    assert chosen is not None
    assert chosen["source"] == "llm_turn1"
    assert chosen["target_file"] == "README.md"
    assert chosen["replace_text"] == "# cortensor-router-mini (v0.4.2)"


def test_build_deterministic_patch_proposals_generic_repo(tmp_path: Path) -> None:
    repo = tmp_path / "custom_cli"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "custom-tool"\nversion = "2.1.0"\n\n[project.scripts]\ncustom-tool = "app:main"\n',
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        'import argparse\n\n__all__ = ["run_sync"]\n\ndef run_sync():\n    return True\n\n'
        'def main():\n    p = argparse.ArgumentParser(prog="custom-tool")\n'
        '    p.add_argument("--fast")\n    return p\n',
        encoding="utf-8",
    )
    (repo / "README.md").write_text(
        "# custom-tool (v1.9.0)\n\n"
        "## Public API\n- `old_removed_fn`\n\n"
        "```bash\ncustom-tool --deprecated-flag\n```\n",
        encoding="utf-8",
    )
    det = compute_drift(repo)
    proposals = build_deterministic_patch_proposals(repo, det)
    assert len(proposals) >= 3
    selected = select_actionable_patch(repo, {"patch_proposals": []}, det)
    assert selected is not None
    assert selected["source"] == "deterministic_fallback"
    assert "--deprecated-flag" in selected["find_text"] or "old_removed_fn" in selected["find_text"] or "1.9.0" in selected["find_text"]


def test_action_policy_deny_vs_allow_end_to_end(tmp_path: Path) -> None:
    def _make_repo(name: str) -> Path:
        repo = tmp_path / name
        repo.mkdir()
        (repo / "pyproject.toml").write_text(
            '[project]\nname = "tiny-cli"\nversion = "1.0.0"\n\n[project.scripts]\ntiny-cli = "tiny:cli"\n',
            encoding="utf-8",
        )
        (repo / "tiny.py").write_text(
            'import argparse\n\n__all__ = ["ping"]\n\ndef ping() -> str:\n    return "ok"\n\n'
            'def cli():\n    p = argparse.ArgumentParser(prog="tiny-cli")\n'
            '    p.add_argument("--dry-run")\n    return p\n',
            encoding="utf-8",
        )
        (repo / "README.md").write_text(
            "# tiny-cli (v1.0.0)\n\n## Public API\n- `ping`\n\n```bash\ntiny-cli --ghost-flag\n```\n",
            encoding="utf-8",
        )
        return repo

    repo_deny = _make_repo("repo_deny")
    before_readme = (repo_deny / "README.md").read_text(encoding="utf-8")
    with _mock_openai_server(repo_deny) as (mock_url, _):
        res_deny = run_specdrift_audit(
            repo_deny,
            base_url=mock_url,
            api_key="sk-mock",
            model="mock/model",
            session_id="mock-deny-01",
            apply_patches=True,
            approval_callback=lambda _t, _a, _id: False,
            enable_subagent=True,
        )
    assert res_deny["structured_output_valid"] is True
    assert res_deny["subagent_structured_valid"] is True
    assert res_deny["approval_decisions"][0]["approved"] is False
    assert (repo_deny / "README.md").read_text(encoding="utf-8") == before_readme
    assert len(res_deny["post_patch_truth"]["findings"]) == 1

    repo_allow = _make_repo("repo_allow")
    base_path = tmp_path / "baseline.json"
    export_drift_baseline(compute_drift(repo_allow), base_path, model_id="mock/model", session_id="seed")
    with _mock_openai_server(repo_allow) as (mock_url, _):
        res_allow = run_specdrift_audit(
            repo_allow,
            base_url=mock_url,
            api_key="sk-mock",
            model="mock/model",
            session_id="mock-allow-01",
            baseline_path=base_path,
            apply_patches=True,
            approval_callback=lambda _t, _a, _id: True,
            enable_subagent=True,
        )
    assert res_allow["structured_output_valid"] is True
    assert res_allow["subagent_structured_valid"] is True
    assert res_allow["approval_decisions"][0]["approved"] is True
    assert "--ghost-flag" not in (repo_allow / "README.md").read_text(encoding="utf-8")
    assert res_allow["post_patch_truth"]["verdict"] == "CLEAN"
    assert res_allow["baseline_diff"]["status"] == "IMPROVED"


def test_cli_scan_exit_codes_and_json_output(capsys: pytest.CaptureFixture[str]) -> None:
    rc_drift = cli_main(["scan", str(SAMPLE_REPO), "--json"])
    assert rc_drift == 2
    out_drift = json.loads(capsys.readouterr().out)
    assert out_drift["verdict"] == "DRIFT_DETECTED"

    rc_clean = cli_main(["scan", str(REPO_ROOT), "--json"])
    assert rc_clean == 0
    out_clean = json.loads(capsys.readouterr().out)
    assert out_clean["verdict"] == "CLEAN"
    assert out_clean["drift_score"] == 0


def test_non_target_cli_flags_are_ignored(tmp_path: Path) -> None:
    repo = tmp_path / "other_cli_repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "mytool"\nversion = "0.2.0"\n\n[project.scripts]\nmytool = "mod:cli"\n',
        encoding="utf-8",
    )
    (repo / "mod.py").write_text(
        'import argparse\n\n__all__ = ["hello"]\n\ndef hello():\n    return "hi"\n\n'
        'def cli():\n    p = argparse.ArgumentParser(prog="mytool")\n'
        '    p.add_argument("--config")\n    return p\n',
        encoding="utf-8",
    )
    (repo / "README.md").write_text(
        "# mytool (v0.2.0)\n\n## Public API\n- `hello`\n\n"
        "```bash\npytest --verbose --cov\ngit commit --amend\nmytool --config prod.toml\n```\n",
        encoding="utf-8",
    )
    snap = compute_drift(repo)
    assert snap["verdict"] == "CLEAN"
    assert snap["findings"] == []


def test_load_drift_baseline_rejects_corrupt_payload(tmp_path: Path) -> None:
    bad_file = tmp_path / "corrupt_bundle.json"
    bad_file.write_text('{"bundle_version": "memory_bundle.v1", "items": "not-a-list"}', encoding="utf-8")
    with pytest.raises(Exception):
        load_drift_baseline(bad_file)


def test_build_runtime_config_structure() -> None:
    cfg = build_runtime_config(base_url="http://127.0.0.1:20128/v1", api_key="sk-test", model="ag/gemini-4-hydrogen-low")
    assert "provider" not in cfg
    assert cfg["default_agent"] == "specdrift-primary"
    assert cfg["providers"]["openai"]["base_url"] == "http://127.0.0.1:20128/v1"
    assert cfg["agents"]["specdrift-primary"]["provider"] == "openai"
