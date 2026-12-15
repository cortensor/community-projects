"""Tests for argument capture and hash generation."""

from __future__ import annotations

import json

from openminion.modules.tool.plugin_api import stable_invocation_hash

from shrinkray.sample_tools import list_repo_files_impl
from shrinkray.tracing import TraceWriter


def test_trace_writer_records_hash_variants_and_session(tmp_path):
    writer = TraceWriter(tmp_path / "trace.jsonl", session_id="s1")
    args = {"root": ""}
    actual = writer.record(tool_name="list_repo_files", args=args, impl=list_repo_files_impl)
    rows = [json.loads(line) for line in (tmp_path / "trace.jsonl").read_text().splitlines()]
    assert actual == stable_invocation_hash(tool="list_repo_files", method="default", args=args)
    assert rows[0]["invocation_hash"] == actual
    assert stable_invocation_hash(tool="list_repo_files", method="default", args={}) in rows[0]["invocation_hashes"]
    assert rows[0]["session_id"] == "s1"
    assert rows[0]["args"] == args


def test_build_toolset_traced_records_invocation_without_apply_defaults(tmp_path, monkeypatch):
    from shrinkray.sample_tools import build_toolset

    monkeypatch.setenv("SHRINKRAY_SAMPLE_ROOT", str(tmp_path))
    (tmp_path / "x.py").write_text("print(1)")
    writer = TraceWriter(tmp_path / "trace.jsonl", session_id="s1")
    tools = build_toolset(writer)
    by_name = {fn.tool_decl.name: fn for fn in tools}
    result = by_name["read_repo_file"](path="x.py")
    assert result == "print(1)"
    row = json.loads((tmp_path / "trace.jsonl").read_text().splitlines()[0])
    assert row["args"] == {"path": "x.py"}
    assert row["session_id"] == "s1"
