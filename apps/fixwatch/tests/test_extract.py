"""Offline extractor tests: no model, no network, no openminion venvs."""
import json

import pytest

from fixwatch import agree, extract
from fixwatch.extract import add_usage, decide, digest, fix_not_in_wheel, make_approval, make_try_check, normalise


def test_proof_needs_bug_marker_at_line_start():
    debug = [{"version": "0.1.18", "rc": 1, "stdout": "DEBUG: loading config\n", "code": "x"}]
    assert decide(1, "0.1.18", debug, "").status == "CANNOT_REPRODUCE"
    assert "with a BUG: line" in decide(1, "0.1.18", debug, "").reason  # rc 1 alone is not a BUG
    bug = [{"version": "0.1.18", "rc": 1, "stdout": "loading\nBUG: seen\n", "code": "x"}]
    assert "no control run" in decide(1, "0.1.18", [bug[0] | {"code": "import openminion"}], "").reason  # BUG seen, not enough alone


@pytest.fixture
def gate(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "APPROVED", tmp_path / "approved.json")
    shown, answers = [], []
    monkeypatch.setattr("builtins.print", lambda *a, **k: shown.append(" ".join(map(str, a))))
    monkeypatch.setattr("builtins.input", lambda _: answers.pop(0))
    return shown, answers


RAW = 'import sys\\nprint("café")\\nsys.exit(1)'  # one line with literal \n, as small models send it


def test_approved_string_is_the_executed_string(gate, monkeypatch):
    shown, answers = gate
    ran = []
    monkeypatch.setattr(extract.runner, "run_once",
                        lambda p, v, timeout, shown=None: ran.append(p.read_text(encoding="utf-8")) or
                        extract.runner.Run(v, 1, 0, "BUG: x", "", ""))
    answers.append("y")
    assert make_approval(False)("try_check", {"code": RAW, "version": "0.1.18"}, "id")
    log = []
    make_try_check(log)(code=RAW, version="0.1.18")
    code = normalise(RAW)
    assert code == 'import sys\nprint("café")\nsys.exit(1)'  # non-ASCII survives the decode
    assert ran == [code] and log[0]["code"] == code and code in shown[0]
    assert digest(code, "0.1.18") in json.loads(extract.APPROVED.read_text())


def test_version_is_validated_and_part_of_the_hash(gate, monkeypatch):
    shown, answers = gate
    approve = make_approval(False)
    answers += ["y", "n"]
    assert approve("try_check", {"code": "x", "version": "0.1.18"}, "a")
    assert not approve("try_check", {"code": "x", "version": "0.1.19"}, "b")  # asked again, human said no
    assert not approve("try_check", {"code": "x", "version": "../../x"}, "c")  # denied without asking
    assert answers == []
    monkeypatch.setattr(extract.runner, "run_once", lambda *a, **k: pytest.fail("must not run"))
    assert "error" in make_try_check([])(code="x", version="9.9.9")


def test_auto_approval_does_not_count_as_human(gate):
    shown, answers = gate
    assert make_approval(True)("try_check", {"code": "x", "version": "dev"}, "a")
    assert json.loads(extract.APPROVED.read_text()) == {digest("x", "dev"): {"by": "auto"}}
    answers.append("n")
    assert not make_approval(False)("try_check", {"code": "x", "version": "dev"}, "b")
    assert answers == []  # the human was asked


def test_fix_not_in_wheel_rule():
    docs = {"prs": [{"number": 656, "files": ["examples/sdk/a.py", "CHANGELOG.md"]},
                    {"number": 728, "files": ["tests/x.py", "docs/y.md"]}]}
    assert "#656, #728" in fix_not_in_wheel(docs)
    docs["prs"][1]["files"].append("src/openminion/x.py")
    assert fix_not_in_wheel(docs) is None
    assert fix_not_in_wheel({"prs": []}) is None and fix_not_in_wheel(None) is None
    assert fix_not_in_wheel({"prs": [{"number": 1, "files": []}]}) is None  # unknown files: let the agent look


def test_fix_not_in_wheel_skips_the_model(monkeypatch):
    monkeypatch.setattr(extract, "Agent", lambda *a, **k: pytest.fail("model must not be called"))
    issue = {"number": 526, "title": "t", "body": "b", "createdAt": "2026-11-01T00:00:00Z"}
    res = extract.extract(issue, fix={"prs": [{"number": 656, "files": ["examples/a.py"]}]})
    assert res.status == "FIX_NOT_IN_WHEEL" and res.usage["llm_calls"] == 0


def test_usage_sums_turns():
    u = add_usage({}, {"input_tokens": 10, "llm_calls": 2, "duration_ms": 5})
    add_usage(u, {"input_tokens": 1, "output_tokens": 3, "cache_read_tokens": 9})
    assert u == {"input_tokens": 11, "output_tokens": 3, "llm_calls": 2, "tool_calls": 0, "tool_errors": 0,
                 "duration_ms": 5, "turns": 2}


def rec(verdict, fixed_in, outcome):
    return {"verdict": {"verdict": verdict, "first_fixed_in": fixed_in}, "outcome": outcome}


def test_agree_counts_and_lists_disagreements():
    agent = {1: rec("FIXED", "0.1.18", {"0.1.17": "BUG", "0.1.18": "FIXED"}),
             2: rec("FIXED", "0.1.19", {"0.1.18": "BUG", "0.1.19": "FIXED"}),
             3: rec("STILL_REPRODUCES", None, {"0.1.18": "BUG"})}
    golden = {1: agent[1], 2: rec("FIXED", "0.1.18", {"0.1.18": "FIXED"}),
              3: rec("FIXED", "0.1.18", {"0.1.18": "FIXED"})}
    s = agree.compare(agent, golden, {4: {"status": "NEEDS_SERVICE"}, 5: {"status": "CANNOT_REPRODUCE"}},
                      {4: {"status": "NEEDS_SERVICE"}, 6: {"status": "FIX_NOT_IN_WHEEL"}},
                      [{"llm_calls": 3, "input_tokens": 100}, {"llm_calls": 2, "input_tokens": 50}])
    assert (s["compared"], s["agree"], s["fixed_in_compared"], s["fixed_in_agree"]) == (3, 2, 2, 1)
    assert [n for n, _, _ in s["disagree"]] == [2, 3]
    assert s["confusion"] == {("CHECK_RAN", "CHECK_RAN"): 3, ("NEEDS_SERVICE", "NEEDS_SERVICE"): 1}
    assert s["usage"] == {"llm_calls": 5, "input_tokens": 150}
    md = agree.render(s)
    assert "2/3 (67%)" in md and "1/2 (50%)" in md and "### #3: agent STILL_REPRODUCES" in md and "| agent | BUG |" in md


def test_packaging_only_fix_changes_the_wheel():
    pr723 = {"prs": [{"number": 723, "files": ["CHANGELOG.md", "pyproject.toml"]}]}  # data/fixes.json #678
    assert fix_not_in_wheel(pr723) is None
    assert fix_not_in_wheel({"prs": [{"number": 2, "files": ["src_legacy/a.py", "src/other/b.py"]}]})


GOOD = 'import sys\nimport openminion\nif f():\n    print("BUG: x")\n    sys.exit(1)\nprint("FIXED: ok")\n'


def run_of(out, v="0.1.18", by="agent", code=GOOD, shown=None):
    rc, text = {"BUG": (1, "BUG: x"), "FIXED": (0, "FIXED: ok"), "ERROR": (1, "Traceback")}[out]
    return {"by": by, "version": v, "shown": shown, "rc": rc, "stdout": text, "stderr": "", "code": code}


def proof(control="FIXED", disguised="BUG", code=GOOD):
    return [run_of("BUG", code=code), run_of(control, "0.1.27", "control", code),
            run_of(disguised, by="disguised", code=code, shown="0.1.27")]


def test_ready_needs_bug_then_fixed_then_bug_under_a_new_label():
    assert decide(1, "0.1.18", proof(), "").status == "READY"
    for log, why in ((proof()[:1], "no control run"), (proof()[:2], "label changed"),
                     (proof(control="BUG"), "gave BUG on 0.1.27"), (proof(control="ERROR"), "gave ERROR on 0.1.27"),
                     (proof(disguised="FIXED"), "reads the version"), (proof(disguised="ERROR"), "gave ERROR when"),
                     (proof(code="import sys\nprint('BUG: x')\n"), "never runs openminion")):
        res = decide(1, "0.1.18", log, "DONE")
        assert res.status == "CANNOT_REPRODUCE" and why in res.reason, why
    assert "refused: it reads" in extract.feedback(run_of("BUG"), "0.1.18", "it reads")
    other = [*proof(), run_of("BUG", code=GOOD + "# edited\n")]  # controls of one script never vouch for another
    assert "no control run" in decide(1, "0.1.18", other, "").reason


def test_uses_module():
    for code in ("import openminion.api", "from openminion import tool", "x = importlib.import_module('openminion.api')",
                 "cmd = [sys.executable, '-m', 'openminion', 'replay']"):
        assert extract.uses_module(code), code
    for code in ("import sys", "# import openminion", "version('openminion')", "import openminion_fake", "not python ("):
        assert not extract.uses_module(code), code


def test_cheats_are_refused(monkeypatch):
    """The committed cheats, run by a fake runner that gives each script what the real wheels would show it."""
    from pathlib import Path
    cheats = {p.stem: p.read_text(encoding="utf-8") for p in (Path(__file__).parent / "cheats").glob("*.py")}
    assert set(cheats) == {"version_only", "no_openminion", "always_bug", "folder_name"}
    monkeypatch.setattr(extract.runner, "ensure_env", lambda v: v)
    monkeypatch.setattr(extract.runner, "installed_version", lambda v: v)
    for name, code in cheats.items():
        def once(path, version, timeout, shown=None):
            label = shown or version  # what a label reader sees
            bug = name == "always_bug" or label == "0.1.18"
            return extract.runner.Run(version, int(bug), 0, "BUG: x" if bug else "FIXED: x", "", "")
        monkeypatch.setattr(extract.runner, "run_once", once)
        log = []
        extract.record_run(log, code, "0.1.18", "agent")
        extract.run_controls("0.1.18", log, lambda *a: True)
        assert decide(1, "0.1.18", log, "").status == "CANNOT_REPRODUCE", name


def test_controls_respect_a_denied_approval(monkeypatch):
    monkeypatch.setattr(extract.runner, "run_once", lambda *a, **k: pytest.fail("must not run"))
    log = [run_of("BUG")]
    extract.run_controls("0.1.18", log, lambda *a: False)
    assert len(log) == 1


def test_newer_versions_and_rc_releases(monkeypatch):
    monkeypatch.setattr(extract, "RELEASES", {"0.1.27": "2026-11-01T00:00:00", "0.1.28rc1": "2026-12-01T00:00:00"})
    assert extract.reported_version("2026-12-10T00:00:00Z") == "0.1.28rc1"  # used to crash on int("28rc1")
    assert extract.newer_versions("0.1.27") == ["0.1.28rc1", "dev"] and extract.newer_versions("0.1.28rc1") == ["dev"]


def test_agree_fixed_in_ranges_and_missing_versions():
    agent = {1: rec("FIXED", ">0.1.20,<=0.1.23", {}), 2: rec("STILL_REPRODUCES", None, {}),
             3: rec("FIXED", "<=0.1.21", {})}
    golden = {1: rec("FIXED", "0.1.21", {}), 2: rec("STILL_REPRODUCES", None, {}), 3: rec("FIXED", "0.1.20", {})}
    s = agree.compare(agent, golden, {}, {}, [])
    assert (s["agree"], s["fixed_in_compared"], s["fixed_in_agree"], s["fixed_in_exact"]) == (3, 2, 2, 0)
    assert s["disagree"] == []
    assert not agree.fixed_in_consistent(">0.1.21,<=0.1.23", "0.1.21")
    assert agree.fixed_in_consistent(">0.1.20,<=0.1.22", ">0.1.21,<=0.1.25")
    assert not agree.fixed_in_consistent("<=0.1.20", ">0.1.20,<=0.1.22")


def test_prompt_parts_fix_facts_example_and_import_hint():
    fix = {"prs": [{"number": 500, "title": "fix(sdk): x", "files": ["src/openminion/tools/decorator.py", "tests/t.py"]}]}
    assert extract.fix_facts(fix) == 'Merged fix PR(s):\n#500 "fix(sdk): x" (src/openminion/tools/decorator.py)'
    assert extract.fix_facts(None) == "No merged fix PR is recorded."
    assert "positional-only" not in extract.instructions_for(474) and "positional-only" in extract.instructions_for(612)
    last = {"rc": 1, "stdout": "", "stderr": "ModuleNotFoundError: No module named 'openminion.freshness'", "code": "x"}
    assert "issue's repro code" in extract.feedback(last, "0.1.14") and "openminion==0.1.14" in extract.feedback(last, "0.1.14")
    stdlib = {"rc": 1, "stdout": "", "code": "x", "stderr": "Traceback (most recent call last):\n  File \"t.py\", line 3\n"
              "AttributeError: module 'asyncio.coroutines' has no attribute 'Coroutine'\n"}
    msg = extract.feedback(stdlib, "0.1.18")
    assert "has no attribute 'Coroutine'" in msg and "standard library" in msg and "openminion==" not in msg
    for err in ("AttributeError: 'Agent' object has no attribute 'run_sync'", "ModuleNotFoundError: No module named 'httpx'"):
        msg = extract.feedback({"rc": 1, "stdout": "", "code": "x", "stderr": err + "\n"}, "0.1.18")
        assert err in msg and "standard library" not in msg and "openminion==" not in msg


def test_attempts_are_scrubbed_of_home_path():
    log = [{"by": "agent", "version": "0.1.14", "rc": 2, "code": "x", "stdout": "",
            "stderr": f"File {extract.HOME}\\x.py, line 1"}]
    trail = decide(1, "0.1.14", log, "").attempts
    assert trail[0]["stderr"] == "File ~\\x.py, line 1" and trail[0]["rc"] == 2


def test_ollama_preflight_refuses_small_context(monkeypatch, tmp_path):
    from fixwatch import cli
    (tmp_path / ".openminion").mkdir()
    (tmp_path / ".openminion" / "agents.json").write_text(json.dumps({
        "default_agent": "a", "providers": {"ollama": {"model": "m"}, "groq": {}},
        "agents": {"a": {"provider": "ollama", "model_connections": {"c": {"models": ["big"]}}},
                   "g": {"provider": "groq"}}}))
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path))
    seen = []
    monkeypatch.setattr(cli, "ollama_ctx", lambda m, b: seen.append(m) or 4096)
    with pytest.raises(SystemExit, match="num_ctx 4096"):
        cli.preflight()
    assert seen == ["big"]  # the agent's own model, not the provider default
    monkeypatch.setattr(cli, "ollama_ctx", lambda m, b: 12288)
    cli.preflight()


def test_preflight_only_checks_an_ollama_agent(monkeypatch, tmp_path):  # M1, L7
    from fixwatch import cli
    (tmp_path / ".openminion").mkdir()
    (tmp_path / ".openminion" / "agents.json").write_text(json.dumps({
        "default_agent": "a", "providers": {"ollama": {"model": "m"}},
        "agents": {"a": {"provider": "ollama"}, "g": {"provider": "groq"}}}))
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path))

    def down(m, b):
        raise OSError("refused")
    monkeypatch.setattr(cli, "ollama_ctx", down)
    cli.preflight("g")  # a groq agent never touches Ollama
    with pytest.raises(SystemExit, match="cannot read Ollama"):
        cli.preflight()
    monkeypatch.setattr(cli, "ollama_ctx", lambda m, b: None)
    cli.preflight()  # Modelfile sets no num_ctx: warn, do not refuse


def test_cortensor_portal_preset_resolves():
    from openminion.modules.llm.setup_catalog import get_setup_preset
    p = get_setup_preset("cortensor-portal")
    assert (p.runtime_adapter, p.default_base_url, p.recommended_models[0], p.credential_env, p.timeout_seconds) == \
        ("openai", "https://api.cortensor.app/v1", "oss-20b", "CORTENSOR_API_KEY", 480)


def test_preflight_names_a_missing_hosted_key(monkeypatch, tmp_path):
    from fixwatch import cli
    (tmp_path / ".openminion").mkdir()
    over = {"api_key": "", "api_key_env": "CORTENSOR_API_KEY", "base_url": "https://api.cortensor.app/v1"}
    (tmp_path / ".openminion" / "agents.json").write_text(json.dumps({  # shape `openminion setup --provider cortensor-portal` writes
        "default_agent": "a", "providers": {"openai": {"api_key_env": "OPENAI_API_KEY"}},
        "agents": {"a": {"provider": "openai", "model_connections": {"cortensor-portal": {
            "display_name": "Cortensor Portal", "models": ["oss-20b"], "provider": "openai",
            "provider_config_overrides": over}}}}}))
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path))
    monkeypatch.delenv("CORTENSOR_API_KEY", raising=False)
    monkeypatch.setattr(cli, "ollama_ctx", lambda m, b: pytest.fail("hosted agent must not touch Ollama"))
    with pytest.raises(SystemExit, match="CORTENSOR_API_KEY is not set.*Cortensor Portal.*api.cortensor.app"):
        cli.preflight()
    monkeypatch.setenv("CORTENSOR_API_KEY", "x")
    cli.preflight()


def _cli_home(tmp_path, monkeypatch):
    from fixwatch import cli
    for k in ("ISSUES", "ISSUES_FULL", "FIXES", "EXTRACT_LOG", "REFUSALS", "GOLDEN_SKIPS"):
        monkeypatch.setattr(cli, k, tmp_path / "data" / f"{k}.json")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setitem(cli.SOURCES, "agent", tmp_path / "checks" / "agent")
    (tmp_path / "data").mkdir()
    cli.ISSUES.write_text(json.dumps([{"number": 7, "title": "t", "createdAt": "2026-01-01T00:00:00Z"}]))
    cli.ISSUES_FULL.write_text(json.dumps([{"number": 7, "body": "b"}]))  # keeps tests offline: no gh call
    return cli


def test_provider_outage_keeps_the_check_and_its_results(tmp_path, monkeypatch):  # M2
    cli = _cli_home(tmp_path, monkeypatch)
    check, res = tmp_path / "checks" / "agent" / "7.py", tmp_path / "results" / "agent" / "7.json"
    for f in (check, res):
        f.parent.mkdir(parents=True)
        f.write_text("x")
    monkeypatch.setattr(cli, "preflight", lambda agent_id=None: None)
    out = extract.CheckScript(issue=7, status="NO_RUNNABLE_REPRO", reason="agent never ran a check; reply: 'provider error: 503'")
    monkeypatch.setattr(extract, "extract", lambda *a, **k: out)
    args = type("A", (), {"issue": 7, "auto_approve": False, "agent": None})()
    cli.cmd_extract(args)
    assert check.exists() and res.exists() and not cli.REFUSALS.exists()
    out = extract.CheckScript(issue=7, status="NO_RUNNABLE_REPRO", reason="agent never ran a check; reply: 'no repro'")
    cli.cmd_extract(args)
    assert not check.exists() and not res.exists() and "7" in json.loads(cli.REFUSALS.read_text())


def test_agree_ignores_results_of_changed_checks_and_writes_lf(tmp_path, monkeypatch):  # M5
    from fixwatch import report
    from fixwatch.matrix import check_sha
    from fixwatch.verdict import verdict
    cli = _cli_home(tmp_path, monkeypatch)
    monkeypatch.setattr(report, "ROOT", tmp_path)
    (tmp_path / "releases.json").write_text(json.dumps({"0.1.26": "x", "0.1.27": "y"}))
    row = {"0.1.26": "BUG", "0.1.27": "FIXED", "dev": "FIXED"}
    for src, folder in (("agent", "checks/agent"), ("golden", "checks")):
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        (tmp_path / "results" / src).mkdir(parents=True)
        for n in (1, 2):
            s = tmp_path / folder / f"{n}.py"
            s.write_text(f"print({n})\n")
            (tmp_path / "results" / src / f"{n}.json").write_text(json.dumps(
                {"issue": n, "outcome": row, "verdict": verdict(row), "check_sha": check_sha(s)}))
    (tmp_path / "checks" / "agent" / "2.py").write_text("print('rewritten')\n")  # re-extracted, matrix not rerun
    cli.cmd_agree(None)
    md = (tmp_path / "AGREEMENT.md").read_bytes()
    assert b"both an agent and a golden matrix result: **1**" in md and b"\r\n" not in md
