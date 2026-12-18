from andal import lint

PROJECT = '''
from openminion import Agent, tool

@tool(min_scope="WORKSPACE_WRITE", dangerous=True)
def archive_ticket(ticket_id: str) -> str:
    """Archive."""
    return "ok"

@tool(name="find", min_scope="READ_ONLY")
def find_customer(email: str, *rest) -> str:
    """Find."""
    return "c"

with Agent(instructions="Always call archive_ticket first.", tools=[archive_ticket, find_customer],
           forced_tools=["find_customer"], output_type=dict) as a:
    a.run("x")
'''


def rules(findings):
    return sorted(f.rule for f in findings)


def test_python_rules(tmp_path):
    (tmp_path / "agent.py").write_text(PROJECT)
    found = lint.scan(tmp_path, env={})
    assert rules(found) == sorted(["invalid-min-scope", "tool-varargs", "forced-tool-unknown",
                                   "tool-named-in-instructions", "output-type-schema",
                                   "dangerous-without-callback"])
    forced = next(f for f in found if f.rule == "forced-tool-unknown")
    assert "'find_customer'" in forced.message and "find" in forced.message  # exposed name is 'find'
    assert found[0].severity == "error"


def test_clean_project_has_no_findings(tmp_path):
    (tmp_path / "ok.py").write_text('''
from openminion import Agent, tool
@tool(min_scope="READ_ONLY", idempotent=True)
def lookup(order_id: str) -> str:
    """Look up."""
    return "x"
with Agent(instructions="Answer order questions.", tools=[lookup], forced_tools=["lookup"]) as a:
    a.run("hi", approval_callback=None)
''')
    assert lint.scan(tmp_path, env={}) == []


def test_agents_json_bom_and_env(tmp_path):
    (tmp_path / ".openminion").mkdir()
    (tmp_path / ".openminion" / "agents.json").write_bytes(b"\xef\xbb\xbf{}")
    found = lint.scan(tmp_path, env={"NO_PROXY": "localhost,[::1]"})
    assert rules(found) == ["agents-json-bom", "no-proxy-ipv6"]


def test_skips_virtualenvs_and_bad_syntax(tmp_path):
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "x.py").write_text(PROJECT)
    (tmp_path / "broken.py").write_text("def (:")
    assert lint.scan(tmp_path, env={}) == []


def test_doctor_profile_from_ledger_rows():
    from andal import doctor
    rows = [{"alias": "m", "repairs": ["retry:upstream_tool_validation_400"], "would_repair": [], "status": 200, "latency_ms": 10, "max_tokens": None},
            {"alias": "m", "repairs": ["max_tokens_escalated"], "would_repair": [], "status": 200, "latency_ms": 30, "max_tokens": 4096},
            {"alias": "raw/m", "repairs": [], "would_repair": ["retry:empty"], "status": 502, "latency_ms": 20, "max_tokens": None},
            {"alias": "ok", "repairs": [], "would_repair": [], "status": 200, "latency_ms": 5, "max_tokens": None}]
    d = doctor.diagnose(rows)
    assert d["m"]["calls_needing_repair"] == 3 and d["m"]["profile"] == {"max_retries": 2, "max_tokens_floor": 4096}
    assert d["m"]["http_errors"] == {"502": 1} and len(d["m"]["advice"]) == 3
    assert d["ok"]["profile"] == {"max_retries": 1} and d["ok"]["advice"] == []
