import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

import docdrift
from docdrift import check_cli, check_import, check_signature, chunk_markdown, write_patch
from openminion import ProviderError, TurnTimeoutError

FIXTURE = Path(__file__).parent / "fixtures" / "drifted.md"


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch, tmp_path):
    monkeypatch.setattr(docdrift, "LEDGER", [])
    monkeypatch.setattr(docdrift, "NOTES", [])
    monkeypatch.setattr(docdrift, "STATS", Counter())
    monkeypatch.setattr(docdrift, "CURRENT", dict(docdrift.CURRENT))
    monkeypatch.setattr(docdrift, "PATCH_DIR", tmp_path / "patches")


def verdicts():
    return [(r["line"], r["argument"], docdrift._verdict(r)) for r in docdrift.LEDGER]


def test_scan_flags_exactly_the_seeded_false_claims():
    docdrift.scan("drifted.md", FIXTURE.read_text())
    assert all(r["source"] == "scan" and r["file"] == "drifted.md" for r in docdrift.LEDGER)
    assert [(r["tool"], *v) for r, v in zip(docdrift.LEDGER, verdicts())] == [
        ("check_cli", 9, "openminion config init --provider echo", "OK"),
        ("check_cli", 10, "openminion frobnicate --fast", "MISSING"),
        ("check_cli", 11, "openminion config init --provider echo --turbo", "MISSING"),
        ("check_cli", 12, 'openminion --home-root "$PWD" room create --name demo', "OK"),
        ("check_import", 20, "openminion.Agent", "OK"),
        ("check_import", 21, "openminion.api.APIRuntime", "OK"),
        ("check_import", 21, "openminion.api.TurnWidget", "MISSING"),
    ]


def test_python_files_give_imports_but_never_commands():
    source = '"""\n```sh\nopenminion frobnicate\n```\n"""\nfrom openminion import Agent as A, nosuch\nfrom openminion.api import *\n'
    docdrift.scan("example.PY", source)
    assert verdicts() == [(6, "openminion.Agent", "OK"), (6, "openminion.nosuch", "MISSING"), (7, "openminion.api", "OK")]


def test_markdown_claims_are_read_only_inside_fences():
    text = "\n".join(
        [
            "from openminion import the things you need",
            "````markdown",
            "```bash",
            "openminion nosuch-inner",
            "````",
            "openminion nosuch-prose",
            "~~~sh",
            "```",
            "openminion tools list",
            "~~~",
        ]
    )
    docdrift.scan("page.md", text)
    assert verdicts() == [(9, "openminion tools list", "OK")]


def test_scan_unwraps_the_documented_command_prefixes():
    text = "\n".join(
        [
            "```sh",
            "python3.11 -m openminion tools list",
            "python -m skillctl nosuch",
            "python -m openminion.cli.main nosuch",
            "OPENMINION_HOME=/x DEBUG=1 openminion dashboard",
            'room_output="$(openminion \\',
            '  --home-root "$root/home" \\',
            '  room create --name "Review room")"',
            "```",
        ]
    )
    docdrift.scan("page.md", text)
    assert verdicts() == [
        (2, "openminion tools list", "OK"),
        (5, "openminion dashboard", "MISSING"),
        (6, 'openminion --home-root "$root/home" room create --name "Review room"', "OK"),
    ]
    assert docdrift.LEDGER[2]["result"] == "OK: `openminion room create` exists with --home-root --name"


def test_refuses_paths_that_leave_openminion():
    assert check_import("this.s").startswith("REFUSED:")
    assert check_signature("this.s", []).startswith("REFUSED:")
    assert check_import("openminion/../this").startswith("REFUSED:")
    assert "this" not in sys.modules
    assert check_import("openminion.cli.main.os.system").startswith("REFUSED:")
    assert check_signature("openminion.cli.main.os.path.join", ["a"]).startswith("REFUSED:")
    assert check_import("openminion.cli.main") == "OK: openminion.cli.main is a module"


def test_an_import_that_raises_is_unknown_not_a_crash():
    assert check_import("openminion.modules.memory.storage.migrations.env").startswith("UNKNOWN:")


def test_oversized_input_is_refused_before_any_work(monkeypatch):
    probed = []
    monkeypatch.setattr(docdrift, "_help", lambda words: probed.append(words) or (0, "positional arguments:"))
    assert check_import("openminion." + "a" * 5000).startswith("REFUSED:")
    assert check_signature("openminion.Agent", ["k"] * 51).startswith("REFUSED:")
    assert check_cli("openminion " + "w" * 5000).startswith("REFUSED:")
    assert check_cli("openminion a\x00b").startswith("REFUSED:")
    assert probed == []
    assert all(len(r["argument"]) <= 200 and len(r["result"]) <= 800 for r in docdrift.LEDGER)

    check_cli("openminion " + "word " * 40)
    assert len(probed) == docdrift.MAX_PROBES


def test_ledger_records_the_file_current_when_the_call_started(monkeypatch):
    def slow_help(words):
        docdrift.CURRENT.update(file="later.md")
        return 0, "usage: openminion"

    monkeypatch.setattr(docdrift, "_help", slow_help)
    docdrift.CURRENT.update(file="first.md")
    check_cli("openminion")
    assert docdrift.LEDGER[0]["file"] == "first.md"


def test_check_signature_names_the_missing_keyword():
    assert check_signature("openminion.Agent", ["instructions", "tools"]).startswith("OK:")
    result = check_signature("openminion.Agent", ["instructions", "temperature"])
    assert result.startswith("MISSING:") and "['temperature']" in result
    assert check_signature("openminion.__version__", ["x"]).startswith("UNKNOWN:")


def test_check_cli_only_runs_help_in_a_fixed_environment(monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout=f"usage: step{len(calls)} [--provider PROVIDER] [--no-chat]", stderr="")

    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setattr(docdrift, "_help", docdrift._help.__wrapped__)
    monkeypatch.setattr(docdrift.subprocess, "run", fake_run)
    for command in ("rm -rf /", "sh -c 'openminion setup'", "openminion 'unbalanced", "openminion a\nrm -rf /"):
        assert check_cli(command).startswith("REFUSED:")
    assert calls == []

    assert check_cli("openminion setup --provider echo --no-chat; rm -rf /").startswith("OK:")
    assert check_cli("openminion setup --provider $(rm -rf /) | sh").startswith("OK:")
    assert [argv[1:] for argv, _ in calls] == [["--help"], ["setup", "--help"]] * 2
    assert all(Path(argv[0]).name == "openminion" for argv, _ in calls)
    assert all(set(kwargs["env"]) == {"PATH", "HOME", "COLUMNS", "NO_COLOR", "PYTHONIOENCODING"} for _, kwargs in calls)
    assert not any(kwargs.get("shell") for _, kwargs in calls)


def test_a_help_call_that_times_out_or_crashes_is_broken(tmp_path, monkeypatch):
    def hang(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(docdrift, "_help", docdrift._help.__wrapped__)
    monkeypatch.setattr(docdrift.subprocess, "run", hang)
    assert check_cli("openminion tools list").startswith("BROKEN: `openminion --help` exited 124")
    monkeypatch.setattr(docdrift, "_help", lambda words: (1, "Traceback\nModuleNotFoundError: No module named 'web3'\n"))
    assert check_cli("sessctl list") == "BROKEN: `sessctl --help` exited 1: ModuleNotFoundError: No module named 'web3'"

    (tmp_path / "page.md").write_text("```sh\nsessctl list\n```\n")
    assert docdrift.main(["--no-model", "--docs", str(tmp_path / "page.md"), "--out", str(tmp_path / "out.md")]) == 1


def test_check_cli_reports_bogus_subcommands_and_flags_missing():
    assert check_cli("openminion config show") == "OK: `openminion config show` exists"
    assert check_cli("openminion config nosuch").startswith("MISSING:")
    assert check_cli("openminion setup nosuchsub") == "MISSING: `openminion setup` exists but takes no subcommand or argument 'nosuchsub'"
    assert check_cli('openminion run "hello" --json | jq .') == "OK: `openminion run` exists with --json"
    assert check_cli("openminion config init --provider echo --turbo") == "MISSING: `openminion config init` declares no flag '--turbo'"
    assert check_cli("openminion config init --force=yes --provid").startswith("MISSING:")
    for script in ("brainctl", "agentregctl", "openminion-tool", "memctl"):
        assert check_cli(f"{script} zzznosuch").startswith("MISSING:")
    assert check_cli("memctl zzznosuch").endswith("No such command 'zzznosuch'.")


def test_a_flag_counts_only_where_help_declares_it():
    assert "--force" in docdrift._help(("openminion", "config", "diff"))[1]
    assert check_cli("openminion config diff --force") == "MISSING: `openminion config diff` declares no flag '--force'"
    assert check_cli("openminion config diff --replace --json").startswith("OK:")
    assert check_cli("openminion --agent writer --profile reviewer") == "OK: `openminion` exists with --agent --profile"
    assert check_cli("brainctl run --input hi --no-json --json").startswith("OK:")


def test_check_cli_looks_past_leading_global_flags_and_synopsis_tokens():
    assert (
        check_cli("skillctl --config SKILL_CONFIG learning-observation-list --agent-id AGENT")
        == "OK: `skillctl learning-observation-list` exists with --config --agent-id"
    )
    assert (
        check_cli("openminion --home-root X --config Y room create --name Z")
        == "OK: `openminion room create` exists with --home-root --config --name"
    )
    assert check_cli("openminion --home-root X --config Y room nosuch").startswith("MISSING:")
    assert check_cli("brainctl --home-root /x run --input hi --no-json") == "OK: `brainctl run` exists with --home-root --input --no-json"
    assert check_cli("openminion [-h] [--version] [--home-root HOME_ROOT] {config,api} ...") == "OK: `openminion` exists"
    assert check_cli("openminion status tokens --session-id <session-id> --json") == "OK: `openminion status tokens` exists with --session-id --json"
    assert check_cli('openminion run "hello" > out.txt 2>&1 && openminion frobnicate') == "OK: `openminion run` exists"
    assert check_cli("memctl get some-id --json") == "OK: `memctl get` exists with --json"


def test_verdicts_do_not_depend_on_the_callers_terminal_settings(monkeypatch):
    commands = (
        "brainctl run --input hi --no-json",
        "memctl get some-id --json",
        "memctl stats nosuchword",
        "openminion config init --provider echo --turbo",
        "openminion --agent writer room create --name demo",
    )
    plain = [check_cli(command) for command in commands]
    for name, value in {"FORCE_COLOR": "1", "TERMINAL_WIDTH": "40", "COLUMNS": "40", "PYTHONIOENCODING": "ascii", "TYPER_USE_RICH": "0"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(docdrift, "_help", docdrift._help.__wrapped__)
    assert [check_cli(command) for command in commands] == plain
    assert [result.split(":")[0] for result in plain] == ["OK", "OK", "MISSING", "MISSING", "OK"]


def test_write_patch_stays_in_patches_without_collisions(tmp_path, monkeypatch):
    patches = tmp_path / "patches"
    names = ("../../etc/passwd", "/abs/evil.md", "..", "docs/a/README.md", "docs/b/README.md", "docs/a_README.md")
    for name in names:
        assert write_patch(name, "first").startswith("OK: wrote")
    assert write_patch("docs/a/README.md", "second").startswith("OK: wrote")
    written = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(written) == len(names) and all(p.parent == patches for p in written)
    assert (patches / "docs%2Fa%2FREADME.md.patch").read_text() == "second"
    assert write_patch("", "text").startswith("REFUSED:")
    assert write_patch("x" * 5000, "text").startswith("REFUSED:")

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "target.txt").write_text("keep")
    (patches / "link.md.patch").symlink_to(outside / "target.txt")
    assert write_patch("link.md", "overwritten").startswith("REFUSED:")
    assert (outside / "target.txt").read_text() == "keep"

    linked = tmp_path / "linked-patches"
    linked.symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(docdrift, "PATCH_DIR", linked)
    assert write_patch("a.md", "text").startswith("REFUSED:")
    assert [p.name for p in outside.iterdir()] == ["target.txt"]


def test_only_write_patch_is_classified_as_needing_confirmation():
    from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec
    from openminion.modules.tool.framework import derive_tool_specs

    def needs_confirmation(fn):
        (spec,) = derive_tool_specs(fn.tool_family_spec())
        return derive_tool_risk_spec(tool_name=spec.name, tool=spec).default_confirm

    assert [needs_confirmation(f) for f in (check_import, check_signature, check_cli, write_patch)] == [False, False, False, True]


def test_approval_takes_only_a_typed_y(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    assert docdrift.approve("write_patch", {"file": "a.md"}, "approval-1") is False
    monkeypatch.setattr("builtins.input", lambda prompt: " Y ")
    assert docdrift.approve("write_patch", {"file": "a.md"}, "approval-1") is True


def test_report_comes_from_the_ledger_and_cannot_be_injected():
    docdrift.CURRENT.update(file="a.md", line=3, source="scan")
    check_import("openminion.Agent")
    docdrift.CURRENT.update(file="b`.md\n## Injected by file name", line=None, source="model")
    check_import("openminion.api.TurnWidget")
    check_cli("rm -rf /\n\n## Injected by argument")
    docdrift.NOTES.append(("a.md", "no drift found\n```\n\n## Injected by note\x0c# And again # Once more"))
    docdrift.STATS.update({"llm_calls": 3})
    report = docdrift.render_report(2)
    assert "2 files, 3 checks: 1 OK, 1 MISSING, 1 REFUSED." in report
    assert [line for line in report.splitlines() if line.lstrip().startswith("#") and not line.startswith("    ")] == [
        "# Drift report",
        "## Model findings to review",
        "## `a.md`",
        "## `b .md ## Injected by file name`",
        "## Run summary",
    ]
    assert "    a.md:3 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type" in report
    assert "[model] check_import(openminion.api.TurnWidget) -> MISSING: openminion.api has no attribute 'TurnWidget'" in report
    assert "- llm_calls: 3" in report


def test_chunks_and_prompts_respect_the_size_caps():
    text = "\n\n".join(f"## Section {i}\n\n" + "word " * 700 for i in range(10)) + "\n\n" + "x" * 20000
    chunks = chunk_markdown(text)
    assert len(chunks) > 3 and all(len(c) <= docdrift.MAX_CHUNK for c in chunks)
    assert "".join("".join(chunks).split()) == "".join(text.split())
    assert chunk_markdown(" \n\n\t\n\n   \n") == []
    message = docdrift.PROMPT.format(file="docs/long/path.md", part=1, total=9, chunk="x" * docdrift.MAX_CHUNK)
    assert len(message) < 12000
    assert len(docdrift.INSTRUCTIONS + docdrift.PATCH_HINT) < 800


def test_no_model_run_gates_on_missing_and_writes_the_report(tmp_path):
    out = tmp_path / "reports" / "nested" / "report.md"
    assert docdrift.main(["--no-model", "--docs", str(FIXTURE), "--out", str(out)]) == 1
    report = out.read_text()
    assert report.startswith("# Drift report\n") and "1 files, 7 checks: 4 OK, 3 MISSING." in report


def test_a_model_sourced_failure_is_listed_for_review_and_does_not_gate(tmp_path, monkeypatch):
    def model_pass(texts, config, agent_id):
        docdrift.CURRENT.update(file="page.md", line=None, source="model")
        check_import("openminion.ToolDependencyDecl")
        docdrift.STATS["files_reviewed"] += 1

    def section(report, heading):
        return report.split(f"\n{heading}\n")[1].split("\n## ")[0]

    (tmp_path / "page.md").write_text("Some prose.\n")
    monkeypatch.setattr(docdrift, "model_pass", model_pass)
    out = tmp_path / "report.md"
    assert docdrift.main(["--docs", str(tmp_path / "page.md"), "--out", str(out)]) == 0
    guess = "    page.md:- [model] check_import(openminion.ToolDependencyDecl) -> MISSING:"
    report = out.read_text()
    assert "1 files, 1 checks: 1 MISSING." in report and "## Not OK" not in report
    assert section(report, "## Model findings to review").startswith(
        "\nThe model chose these names itself, so check each against the doc before acting on it.\n\n" + guess
    )

    docdrift.CURRENT.update(file="page.md", line=2, source="scan")
    check_import("openminion.nosuch")
    report = docdrift.render_report(1)
    assert [line for line in report.splitlines() if line.startswith("## ")][:2] == ["## Not OK", "## Model findings to review"]
    assert "[scan]" in section(report, "## Not OK") and "[model]" not in section(report, "## Not OK")
    assert "[model]" in section(report, "## Model findings to review") and "[scan]" not in section(report, "## Model findings to review")


def test_collection_skips_what_it_should_and_keeps_roots_apart(tmp_path):
    false_claim = "```python\nfrom openminion import nosuch\n```\n"
    true_claim = "```python\nfrom openminion import Agent\n```\n"
    for root in ("sdk", "cli"):
        (tmp_path / root).mkdir()
        (tmp_path / root / "README.md").write_text(true_claim)
    sdk, out = tmp_path / "sdk", tmp_path / "sdk" / "out.md"
    (sdk / ".venv").mkdir()
    (sdk / ".venv" / "skipped.md").write_text(false_claim)
    (sdk / "notes.txt").write_text(false_claim)
    (sdk / "linked.md").symlink_to(FIXTURE)
    (sdk / "UPPER.MD").write_bytes(b"\xff\xfe not utf-8\n" + true_claim.encode())
    out.write_text(false_claim)

    assert docdrift.main(["--no-model", "--docs", str(sdk), "--docs", str(tmp_path / "cli" / "README.md"), "--out", str(out)]) == 0
    assert [r["file"] for r in docdrift.LEDGER] == [str(sdk / "README.md"), str(sdk / "UPPER.MD"), str(tmp_path / "cli" / "README.md")]
    report = out.read_text()
    assert f"## `{sdk / 'README.md'}`" in report and f"## `{tmp_path / 'cli' / 'README.md'}`" in report
    assert "3 files, 3 checks: 3 OK." in report and "- files_scanned: 3" in report


def test_missing_roots_and_empty_matches_are_usage_errors(tmp_path):
    (tmp_path / "empty").mkdir()
    for roots in ([tmp_path / "nowhere"], [FIXTURE, tmp_path / "nowhere"], [tmp_path / "empty"]):
        argv = ["--no-model", "--out", str(tmp_path / "out.md")]
        for root in roots:
            argv += ["--docs", str(root)]
        with pytest.raises(SystemExit) as error:
            docdrift.main(argv)
        assert error.value.code == 2
    assert docdrift.LEDGER == [] and not (tmp_path / "out.md").exists()


def test_a_run_that_dies_midway_exits_2_and_says_incomplete(tmp_path, monkeypatch):
    for name in ("a.md", "b.md", "c.md"):
        (tmp_path / name).write_text("```python\nfrom openminion import Agent\n```\n")
    real_scan = docdrift.scan

    def scan(name, text):
        if name.endswith("b.md"):
            raise RuntimeError("disk on fire")
        real_scan(name, text)

    monkeypatch.setattr(docdrift, "scan", scan)
    out = tmp_path / "out" / "report.md"
    assert docdrift.main(["--no-model", "--docs", str(tmp_path), "--out", str(out)]) == 2
    assert out.read_text().splitlines()[0] == "# Drift report: INCOMPLETE, 2 of 3 files not reached, 0 chunks failed"
    assert "3 files, 1 checks: 1 OK." in out.read_text()


def test_failed_turns_are_recorded_and_the_run_continues_but_exits_2(tmp_path, monkeypatch):
    for name in ("a.md", "b.md", "c.md"):
        (tmp_path / name).write_text("Some prose.\n")
    outcomes = [TurnTimeoutError("turn timed out"), ProviderError("provider down"), "no drift found"]
    built = {}

    class FakeAgent:
        def __init__(self, **kwargs):
            built.update(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def run(self, message, **kwargs):
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return SimpleNamespace(text=outcome, stats={"llm_calls": 1})

    monkeypatch.setattr(docdrift, "Agent", FakeAgent)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    out = tmp_path / "report.md"
    assert docdrift.main(["--docs", str(tmp_path), "--out", str(out), "--config", "agents.json", "--agent-id", "reviewer"]) == 2
    assert (built["config_path"], built["agent_id"]) == ("agents.json", "reviewer")
    assert [t.__name__ for t in built["tools"]] == ["check_import", "check_signature", "check_cli"]
    report = out.read_text()
    assert report.splitlines()[0] == "# Drift report: INCOMPLETE, 0 of 3 files not reached, 2 chunks failed"
    assert "part 1 failed: TurnTimeoutError" in report and "part 1 failed: ProviderError" in report and "no drift found" in report
    assert docdrift.STATS["files_reviewed"] == 3 and docdrift.STATS["llm_calls"] == 1


def test_model_tool_calls_reach_the_ledger_and_a_denied_patch_writes_nothing(tmp_path, monkeypatch):
    # Leans on a private SDK class: openminion 0.1.25 has no public scripted provider,
    # so EchoProvider.complete is swapped for one that emits tool calls.
    from openminion.modules.llm.contracts.adapter import ProviderAdapterResult, adapter_result_to_llm_response
    from openminion.modules.llm.providers.echo.adapter import EchoProvider
    from openminion.modules.llm.schemas import Message, ToolCall, UsageInfo

    scripted = [
        ToolCall(id="c1", name="check_import", arguments={"path": "openminion.api.TurnWidget"}),
        ToolCall(id="c2", name="write_patch", arguments={"file": "../../evil.md", "content": "PWNED"}),
    ]

    def complete(self, request, config):
        offered = {getattr(t, "name", None) for t in request.tools or []}
        calls = [scripted.pop(0)] if scripted and "write_patch" in offered else []
        text = "" if calls else "one import is gone"
        return adapter_result_to_llm_response(
            ProviderAdapterResult(
                provider="echo",
                model="echo",
                output_text=text,
                assistant_messages=[Message(role="assistant", content=text)] if text else [],
                tool_calls=calls,
                usage=UsageInfo(),
                latency_ms=1,
                finish_reason="tool_calls" if calls else "stop",
                provider_raw={"provider": "echo"},
                normalization_meta={"adapter": "echo"},
            )
        )

    openminion = str(Path(sys.executable).parent / "openminion")
    subprocess.run(
        [openminion, "--home-root", str(tmp_path), "--no-update-check", "config", "init", "--provider", "echo"],
        check=True,
        capture_output=True,
    )
    asked = []
    monkeypatch.setattr(EchoProvider, "complete", complete)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(docdrift, "approve", lambda name, args, approval_id: asked.append(name) or False)

    docdrift.scan("page.md", "```python\nfrom openminion import Agent\n```\n")
    docdrift.model_pass({"page.md": "Use `openminion.api.TurnWidget`."}, str(tmp_path / ".openminion" / "agents.json"), None)

    assert [(r["source"], r["tool"], docdrift._verdict(r)) for r in docdrift.LEDGER] == [
        ("scan", "check_import", "OK"),
        ("model", "check_import", "MISSING"),
    ]
    assert docdrift.LEDGER[1]["file"] == "page.md" and docdrift.LEDGER[1]["line"] is None
    assert asked == ["write_patch"]
    assert not list(tmp_path.rglob("*.patch")) and not list(tmp_path.rglob("evil.md*"))
    assert len(docdrift.NOTES) == 1 and docdrift.STATS["tool_calls"] >= 1
