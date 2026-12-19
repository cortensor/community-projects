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


def test_cross_file_patterns_from_field_run(tmp_path):
    """Regression for false positives found on real Hackathon #5 projects (evidence/lint-field)."""
    (tmp_path / "models.py").write_text("class Plan:\n    title: str\n    bug_summary: str\n    issue_number: int | None = None\n")
    (tmp_path / "prompts.py").write_text('PLANNER = "Return JSON with title and bug_summary."\n')
    (tmp_path / "tools.py").write_text('''
from openminion import tool
def make_publish_tool():
    @tool(min_scope="WRITE_SAFE", dangerous=True)
    def publish_comment(body: str) -> str:
        """Publish."""
        return "ok"
    return publish_comment
''')
    (tmp_path / "app.py").write_text('''
from openminion import Agent
from models import Plan
from prompts import PLANNER
from tools import make_publish_tool
def publish(gate):
    publish_tool = make_publish_tool()
    with Agent(instructions="Publish.", tools=[publish_tool], forced_tools=["publish_comment"]) as a:
        a.run("go", approval_callback=gate)
def plan():
    with Agent(instructions=PLANNER, output_type=Plan) as a:
        a.run("plan")
def judge():
    with Agent(instructions="Judge.", output_type=Plan) as a:
        a.run('Reply with JSON: {"title": "...", "bug_summary": "..."}')
''')
    assert lint.scan(tmp_path, env={}) == []
    (tmp_path / "app.py").write_text(
        "from openminion import Agent\nfrom models import Plan\n"
        "with Agent(instructions='Return a Plan.', output_type=Plan) as a:\n    a.run('x')\n")
    assert rules(lint.scan(tmp_path, env={})) == ["dangerous-without-callback", "output-type-schema"]


def test_schema_pasted_with_model_json_schema_counts_as_described(tmp_path):
    """Third field pass (#259): instructions built from Model.model_json_schema() name every field at run time."""
    (tmp_path / "app.py").write_text(
        "import json\nfrom openminion import Agent\nclass Triage:\n    label: str\n    duplicate_of: int\n"
        "CLASSIFY = 'Return JSON matching:' + json.dumps(Triage.model_json_schema())\n"
        "def a():\n    return Agent(instructions=CLASSIFY, output_type=Triage)\n"
        "def b():\n    s = Triage.model_json_schema()\n    return Agent(instructions=f'Schema: {s}', output_type=Triage)\n"
        "def c():\n    return Agent(instructions='Reply with Triage JSON.', output_type=Triage)\n")
    found = lint.scan(tmp_path, env={})
    assert [(f.rule, f.line) for f in found] == [("output-type-schema", 13)]  # only c(), which names no field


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


def test_doctor_apply_writes_per_model_profiles(tmp_path):
    import json
    from andal import doctor
    rows = [{"alias": "portal/oss-20b", "status": 502 if i % 2 else 200, "latency_ms": 20000 + i, "repairs": ["retry:http_502"],
             "would_repair": []} for i in range(6)]
    diag = doctor.diagnose(rows)
    assert diag["portal/oss-20b"]["profile"]["hedge_after_seconds"] == 20
    cfg = json.loads(doctor.apply(diag, tmp_path / "andal.json").read_text())
    assert cfg["models"]["portal/oss-20b"]["upstream"] == "portal" and cfg["models"]["portal/oss-20b"]["max_retries"] == 2


def test_trajectory_is_an_ordered_subsequence():
    from andal.bench import trajectory_ok
    log = [("find_customer", {}), ("lookup_order", {}), ("list_orders", {})]
    assert trajectory_ok("tool_chain", log) is True
    assert trajectory_ok("tool_chain", list(reversed(log))) is False
    assert trajectory_ok("structured", log) is None


def test_lowercase_scope_is_flagged_because_it_crashes_at_run_time(tmp_path):
    (tmp_path / "a.py").write_text(
        "from openminion import tool\n@tool(min_scope='read_only', idempotent=True)\ndef f(x: str) -> str:\n    return x\n")
    from andal import lint
    assert [f.rule for f in lint.scan(tmp_path)] == ["invalid-min-scope"]


def test_doctor_recommends_strict_only_when_nothing_lenient_was_needed():
    from andal import doctor
    clean = [{"alias": "a", "repairs": ["retry:http_503"], "would_repair": [], "status": 200, "latency_ms": 9} for _ in range(10)]
    lenient = clean[:9] + [{"alias": "a", "repairs": ["unknown_tool_call_dropped"], "would_repair": [], "status": 200, "latency_ms": 9}]
    assert doctor.diagnose(clean)["a"]["profile"]["strict"] is True
    d = doctor.diagnose(lenient)["a"]
    assert "strict" not in d["profile"] and d["lenient_repairs"] == 1 and "andal replay --strict" in doctor.render({"a": d})
