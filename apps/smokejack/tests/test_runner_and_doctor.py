import json
import sqlite3
import textwrap
from pathlib import Path

from smokejack.checks import Assertion, Step
from smokejack.cli import main
from smokejack.runner import resolve_command, run_step

SCRIPT_OK = textwrap.dedent('''
    import json, os, sqlite3, sys, pathlib
    home = pathlib.Path(os.environ["OPENMINION_HOME"])
    db = home / ".openminion" / "telemetry" / "telemetry.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, turn_id TEXT, "
              "event_type TEXT, timestamp REAL, schema_version TEXT, event_id TEXT, trace_key TEXT, "
              "invocation_id TEXT, execution_id TEXT, agent_id TEXT, mode TEXT, data TEXT)")
    import time
    c.execute("INSERT INTO events (session_id, turn_id, event_type, timestamp, schema_version, event_id, data) "
              "VALUES ('s', 't', 'llm.call.completed', ?, '1', 'e', ?)",
              (time.time(), json.dumps({"purpose": "entry", "tool_schema_count": int(os.environ.get("SCHEMAS", "0"))})))
    c.commit()
    print("template:", (home / ".openminion" / "agents.json").read_text())
    print("home:", home)
''')


def tool_step(sid="probe", **env):
    return Step(
        id=sid, title="probe", command=["python", "probe.py"], timeout=30, env=env,
        assertions=[
            Assertion(kind="exit_code", equals=0),
            Assertion(kind="telemetry", event="llm.call.completed",
                      where=[__import__("smokejack.checks", fromlist=["Condition"]).Condition("tool_schema_count", ">=", 1)]),
        ])


def make_repo(tmp_path, script=SCRIPT_OK):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "probe.py").write_text(script)
    return repo


def test_step_runs_in_fresh_seeded_home_and_reads_telemetry(tmp_path):
    repo = make_repo(tmp_path)
    template = tmp_path / "agents.json"
    template.write_text('{"marker": "from-template"}')
    ok = run_step(tool_step(SCHEMAS="2"), repo=repo, home_template=template)
    assert ok.status == "pass"
    assert "from-template" in ok.stdout
    bad = run_step(tool_step(SCHEMAS="0"), repo=repo, home_template=template)
    assert bad.status == "fail"
    assert [a.description for a in bad.failed_assertions] == ["telemetry llm.call.completed where tool_schema_count >= 1 present"]
    assert "tool_schema_count seen: [0]" in bad.failed_assertions[0].observed
    assert bad.key_events and bad.key_events[0]["tool_schema_count"] == 0
    # each run used its own home, and the homes are cleaned up
    assert ok.home != bad.home and not Path(ok.home).exists()


def test_temp_home_is_not_the_callers_home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path / "real-home"))
    repo = make_repo(tmp_path)
    r = run_step(tool_step(), repo=repo, home_template=None)
    assert "real-home" not in r.stdout
    assert not (tmp_path / "real-home").exists()


def test_timeout_kills_the_process_group(tmp_path):
    repo = make_repo(tmp_path, "import time; time.sleep(60)")
    step = Step(id="slow", title="slow", command=["python", "probe.py"], timeout=1,
                assertions=[Assertion(kind="exit_code", equals=0)])
    r = run_step(step, repo=repo, home_template=None)
    assert r.timed_out and r.status == "fail" and r.duration_s < 20
    assert "timed out" in r.failed_assertions[0].observed


def test_missing_executable_is_an_error_not_a_crash(tmp_path):
    step = Step(id="nope", title="nope", command=["definitely-not-a-binary-xyz"], timeout=5,
                assertions=[Assertion(kind="exit_code", equals=0)])
    r = run_step(step, repo=tmp_path, home_template=None)
    assert r.status == "error" and "could not start" in r.error


def test_resolve_command_uses_the_interpreter_environment():
    import sys

    assert resolve_command(["python", "x.py"]) == [sys.executable, "x.py"]
    assert resolve_command(["definitely-not-a-binary-xyz", "a"]) == ["definitely-not-a-binary-xyz", "a"]


CHECKS = textwrap.dedent('''
    [target]
    name = "Demo"
    repo = "o/r"

    [[step]]
    id = "good"
    command = ["python", "-c", "print('hello')"]
    [[step.assert]]
    kind = "stdout"
    matches = "hello"

    [[step]]
    id = "bad"
    command = ["python", "-c", "import sys; print('leak sk-or-v1-abcdefghijklmnop1234567890 at HOMEDIR'); sys.exit(4)"]
    [[step.assert]]
    kind = "exit_code"
    equals = 0
    why = "must succeed"
''')


def test_doctor_no_model_writes_redacted_reports(tmp_path, monkeypatch, capsys):
    checks = tmp_path / "checks.toml"
    checks.write_text(CHECKS.replace("HOMEDIR", str(Path.home()) + "/secret-project"))
    out = tmp_path / "out"
    code = main(["doctor", "--target", str(tmp_path), "--checks", str(checks), "--out", str(out), "--no-model"])
    assert code == 1
    report = json.loads((out / "report.json").read_text())
    assert report["summary"] == {"pass": 1, "fail": 1, "error": 0}
    assert report["mode"] == "no-model"
    assert [s["status"] for s in report["steps"]] == ["pass", "fail"]
    md = (out / "report.md").read_text()
    assert "| `bad` | FAIL | 4 |" in md
    for text in (md, json.dumps(report)):
        assert "sk-or-v1" not in text and str(Path.home()) not in text
    assert "~/secret-project" in md
    assert not (out / "issues").exists()  # no diagnosis, no drafts
    assert "1 passed, 1 failed" in capsys.readouterr().out


def test_doctor_only_flag_and_bad_inputs(tmp_path, capsys):
    checks = tmp_path / "checks.toml"
    checks.write_text(CHECKS)
    out = tmp_path / "out"
    assert main(["doctor", "--target", str(tmp_path), "--checks", str(checks), "--out", str(out),
                 "--no-model", "--only", "good"]) == 0
    assert json.loads((out / "report.json").read_text())["summary"]["pass"] == 1
    assert main(["doctor", "--target", str(tmp_path), "--checks", str(checks), "--only", "zzz", "--no-model"]) == 2
    assert main(["doctor", "--target", str(tmp_path / "missing"), "--checks", str(checks)]) == 2
    assert main(["doctor", "--target", str(tmp_path), "--checks", str(tmp_path / "nope.toml")]) == 2
    err = capsys.readouterr().err
    assert "unknown step id" in err and "not found" in err


def test_seed_home_moves_absolute_paths_out_of_the_template_home(tmp_path):
    from smokejack.runner import seed_home

    old = tmp_path / "lab" / "home"
    (old / ".openminion").mkdir(parents=True)
    template = old / ".openminion" / "agents.json"
    template.write_text(json.dumps({
        "storage": {"path": f"{old}/.openminion/state/openminion.db"},
        "other": {"elsewhere": "/srv/shared/x.db", "list": [f"{old}/a", "keep"]},
        "api_key_env": "OPENROUTER_API_KEY"}))
    new = tmp_path / "fresh" / "home"
    seed_home(new, template)
    cfg = json.loads((new / ".openminion" / "agents.json").read_text())
    assert cfg["storage"]["path"] == f"{new}/.openminion/state/openminion.db"
    assert cfg["other"] == {"elsewhere": "/srv/shared/x.db", "list": [f"{new}/a", "keep"]}
    assert str(old) not in (new / ".openminion" / "agents.json").read_text()
    assert cfg["api_key_env"] == "OPENROUTER_API_KEY"  # key names pass through, values are never read


def test_seed_home_copies_non_json_templates_untouched(tmp_path):
    from smokejack.runner import seed_home

    template = tmp_path / "agents.json"
    template.write_text("not json at all")
    seed_home(tmp_path / "h", template)
    assert (tmp_path / "h" / ".openminion" / "agents.json").read_text() == "not json at all"


def test_step_config_overrides_are_written_into_the_fresh_home(tmp_path):
    repo = make_repo(tmp_path)
    template = tmp_path / "agents.json"
    template.write_text('{"runtime": {"chat_turn_timeout_seconds": 90.0, "other": 1}}')
    step = tool_step()
    step.config = {"runtime.chat_turn_timeout_seconds": 240, "module_configs.brain.mission": {"enabled": False}}
    res = run_step(step, repo=repo, home_template=template)
    cfg = json.loads(res.stdout.split("template: ", 1)[1].split("\nhome:", 1)[0])
    assert cfg["runtime"] == {"chat_turn_timeout_seconds": 240, "other": 1}
    assert cfg["module_configs"]["brain"]["mission"] == {"enabled": False}


def test_failed_assertions_are_split_into_known_and_unexplained(tmp_path):
    repo = make_repo(tmp_path)
    template = tmp_path / "agents.json"
    template.write_text("{}")
    step = tool_step(SCHEMAS="0")
    step.assertions[1].known = "#248"
    res = run_step(step, repo=repo, home_template=template)
    assert res.known_refs == ["#248"] and res.unexplained == 0 and res.fully_known
    step.assertions.append(Assertion(kind="stdout", matches="never printed"))
    res = run_step(step, repo=repo, home_template=template)
    assert res.known_refs == ["#248"] and res.unexplained == 1 and not res.fully_known


def test_doctor_skips_diagnosis_for_known_failures_and_names_the_issue(tmp_path, capsys):
    repo = make_repo(tmp_path)
    checks = tmp_path / "c.toml"
    checks.write_text(textwrap.dedent('''
        [target]
        name = "T"
        [[known]]
        ref = "#248"
        title = "tools hidden"
        url = "https://example.test/248"
        [[step]]
        id = "probe"
        command = ["python", "probe.py"]
        [[step.assert]]
        kind = "stdout"
        matches = "never printed"
        known = "#248"
    '''))
    out = tmp_path / "out"
    code = main(["doctor", "--target", str(repo), "--checks", str(checks), "--out", str(out)])
    assert code == 1
    report = json.loads((out / "report.json").read_text())
    step = report["steps"][0]
    assert step["triage"]["kind"] == "known" and step["triage"]["refs"][0]["url"] == "https://example.test/248"
    assert step["diagnosis"] is None and report["mode"] == "no-model"
    assert "known: #248" in (out / "report.md").read_text()


def test_diagnose_flag_adds_the_known_issue_to_the_diagnosis(tmp_path, monkeypatch):
    import smokejack.diagnose as dg
    from smokejack.models import Diagnosis

    class FakeSession:
        workaround = {"path": "native"}
        approvals: list = []

        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def diagnose(self, result):
            return dg.DiagnosisOutcome(step_id=result.step.id, diagnosis=Diagnosis(summary="s", suspected_root_cause="c"))

    monkeypatch.setattr(dg, "DiagnosisSession", FakeSession)
    repo = make_repo(tmp_path)
    template = tmp_path / "agents.json"
    template.write_text("{}")
    checks = tmp_path / "c.toml"
    checks.write_text(textwrap.dedent('''
        [target]
        name = "T"
        [[known]]
        ref = "#248"
        title = "tools hidden"
        url = "https://example.test/248"
        [[step]]
        id = "probe"
        command = ["python", "probe.py"]
        [[step.assert]]
        kind = "stdout"
        matches = "never printed"
        known = "#248"
    '''))
    out = tmp_path / "out"
    main(["doctor", "--target", str(repo), "--checks", str(checks), "--out", str(out),
          "--home-template", str(template), "--diagnose", "probe"])
    diag = json.loads((out / "report.json").read_text())["steps"][0]["diagnosis"]
    assert diag["is_known_upstream"] and diag["upstream_refs"] == ["https://example.test/248"]


def test_fixed_issue_that_fails_again_is_a_regression_and_a_pass_confirms_the_fix(tmp_path):
    repo = make_repo(tmp_path)
    template = tmp_path / "agents.json"
    template.write_text("{}")
    step = tool_step(SCHEMAS="0")
    step.assertions[1].known = "#248"
    res = run_step(step, repo=repo, home_template=template, fixed_refs={"#248"})
    assert res.regressions == ["#248"] and res.known_refs == [] and res.unexplained == 1 and not res.fully_known
    step = tool_step(SCHEMAS="2")
    step.assertions[1].known = "#248"
    res = run_step(step, repo=repo, home_template=template, fixed_refs={"#248"})
    assert res.status == "pass" and res.fixed_confirmed == ["#248"]


def _doctor_with_fixed_in(tmp_path, monkeypatch, schemas, version):
    import smokejack.environment as envmod

    monkeypatch.setattr(envmod, "package_version", lambda name: version if name == "openminion" else "x")
    monkeypatch.setenv("SCHEMAS", schemas)
    repo = make_repo(tmp_path)
    checks = tmp_path / "c.toml"
    checks.write_text(textwrap.dedent('''
        [[known]]
        ref = "#248"
        title = "tools hidden"
        url = "https://example.test/248"
        fixed_in = "0.1.5"
        [[step]]
        id = "probe"
        command = ["python", "probe.py"]
        [[step.assert]]
        kind = "telemetry"
        event = "llm.call.completed"
        where = [{ field = "tool_schema_count", op = ">=", value = 1 }]
        known = "#248"
    '''))
    out = tmp_path / "out"
    code = main(["doctor", "--target", str(repo), "--checks", str(checks), "--out", str(out), "--no-model"])
    return code, json.loads((out / "report.json").read_text())["steps"][0], (out / "report.md").read_text()


def test_report_says_fixed_in_when_the_step_passes_on_the_fixed_version(tmp_path, monkeypatch):
    code, step, md = _doctor_with_fixed_in(tmp_path, monkeypatch, "2", "0.1.5")
    assert code == 0 and step["triage"]["kind"] == "fixed"
    assert "fixed in 0.1.5: #248" in md


def test_report_says_regression_when_a_fixed_step_fails_again(tmp_path, monkeypatch):
    code, step, md = _doctor_with_fixed_in(tmp_path, monkeypatch, "0", "0.1.6")
    assert code == 1 and step["triage"]["kind"] == "regression"
    assert "REGRESSION: #248" in md


def test_old_version_keeps_the_failure_as_known(tmp_path, monkeypatch):
    code, step, _ = _doctor_with_fixed_in(tmp_path, monkeypatch, "0", "0.1.4")
    assert code == 1 and step["triage"]["kind"] == "known"
