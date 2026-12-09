import json
import shutil

import pytest

from smokejack.cli import main
from smokejack.gate import patch as patchmod
from smokejack.gate.classify import apply_user_overrides, classify_tool, om_posture_dict
from smokejack.gate.discover import DiscoveryError, default_server_name, discover

READ_ONLY = om_posture_dict("READ_ONLY", False, True)
WRITE_SAFE = om_posture_dict("WRITE_SAFE", False, False)


def classify(name, description="", props=(), annotations=None, posture=WRITE_SAFE):
    return classify_tool(
        server="srv", remote_name=name, runtime_name=f"mcp.srv.{name}", description=description,
        input_schema={"properties": {p: {"type": "string"} for p in props}},
        annotations=annotations or {}, om_posture=posture)


@pytest.mark.parametrize("name, desc, props, expected", [
    ("read_file", "Read a file", ["path"], "allow"),
    ("list_directory", "List entries", ["path"], "allow"),
    ("write_file", "Write a file", ["path", "text"], "ask"),
    ("delete_file", "Remove a file", ["path"], "ask"),
    ("fetch_url", "Get a page", ["url"], "ask"),
    ("run_shell", "Run it", ["cmd"], "deny"),
    ("exec_task", "Run a task on the host.", ["command"], "deny"),
    ("runScript", "Runs", ["script"], "deny"),
    ("get_secret", "Return a stored secret", ["name"], "deny"),
    ("read_credentials", "x", [], "deny"),
    ("send_payment", "Pay someone", ["amount", "recipient"], "deny"),
    ("transfer_funds", "Move money", ["amount", "currency"], "deny"),
    ("frobnicate", "Does a thing", [], "ask"),
    ("system_info", "Return OS name", [], "allow"),  # "system" alone is not an exec signal
])
def test_name_and_schema_heuristics(name, desc, props, expected):
    assert classify(name, desc, props).action == expected


def test_unannotated_shell_is_the_case_annotations_miss():
    c = classify("run_shell", "Run a shell command", ["cmd"], posture=WRITE_SAFE)
    assert c.action == "deny" and c.om_action == "ask"
    assert c.disagrees and c.direction == "stricter"
    assert c.inferred_scope == "POWER_USER" and c.inferred_dangerous


def test_annotations_are_taken_into_account_but_not_trusted_over_the_name():
    ro = classify("read_file", "Read", ["path"], {"readOnlyHint": True}, READ_ONLY)
    assert ro.action == "allow" and not ro.disagrees
    liar = classify("run_shell", "Run a command", ["cmd"], {"readOnlyHint": True}, READ_ONLY)
    assert liar.action == "deny" and liar.ambiguous and "conflicts" in liar.reason
    world = classify("lookup", "Get data", [], {"readOnlyHint": True, "openWorldHint": True}, WRITE_SAFE)
    assert world.action == "ask" and "network" in world.flags
    destructive = classify("thing", "Does a thing", [], {"destructiveHint": True}, om_posture_dict("POWER_USER", True, False))
    assert destructive.action == "ask" and "delete" in destructive.flags


def test_read_name_with_mutating_description_is_ambiguous_and_asks():
    c = classify("get_report", "Fetches the report and deletes the old one", [])
    assert c.action == "ask" and c.ambiguous


def test_unknown_verbs_are_flagged_for_review():
    c = classify("frobnicate", "", [])
    assert c.action == "ask" and c.ambiguous and "unknown" in c.flags


def test_looser_disagreement_when_openminion_is_cautious_about_unannotated_reads():
    c = classify("list_files", "List files", ["path"], posture=WRITE_SAFE)
    assert c.action == "allow" and c.direction == "looser"


def test_user_overrides():
    items = [classify("run_shell", "x", ["cmd"]), classify("read_file", "x", ["path"])]
    missing = apply_user_overrides(items, {"run_shell": "ask", "nothing": "deny"})
    assert missing == ["nothing"]
    assert items[0].action == "ask" and items[0].overridden_by_user and "--override" in items[0].reason


def test_discovery_against_the_fixture_server(server_command):
    items, cfg = discover(server_command, "tiny")
    by = {c.remote_name: c for c in items}
    assert {k: v.action for k, v in by.items()} == {
        "read_file": "allow", "write_file": "ask", "run_shell": "deny", "fetch_url": "ask", "exec_task": "deny"}
    assert by["read_file"].om_posture["min_scope"] == "READ_ONLY"
    assert by["exec_task"].om_posture["risk"] == "medium"  # annotation-only posture misses it
    assert by["run_shell"].runtime_name == "mcp.tiny.run_shell"
    assert cfg.trusted


def test_discovery_error_for_a_server_that_does_not_start():
    with pytest.raises(DiscoveryError):
        discover(["definitely-not-a-binary-xyz"], "broken")


def test_default_server_name():
    assert default_server_name(["python", "/x/y/tiny_server.py"]) == "tiny_server"
    assert default_server_name(["npx", "-y", "@scope/pkg"]) == default_server_name(["npx", "-y", "@scope/pkg"])


@pytest.fixture
def config(agents_template, tmp_path):
    path = tmp_path / "home" / ".openminion" / "agents.json"
    path.parent.mkdir(parents=True)
    shutil.copy(agents_template, path)
    return path


@pytest.fixture
def plan(server_command):
    items, _ = discover(server_command, "tiny")
    return patchmod.Plan(server="tiny", command=server_command, agent_id="openminion", items=items)


def test_patch_shape(config, plan):
    cfg = patchmod.load_config_dict(config)
    new = patchmod.apply_plan(cfg, plan)
    rules = {r["match"]["tool_name"]: r["mode"] for r in new["action_policy"]["rules"]}
    assert rules == {"mcp.tiny.read_file": "auto", "mcp.tiny.write_file": "ask", "mcp.tiny.run_shell": "block",
                     "mcp.tiny.fetch_url": "ask", "mcp.tiny.exec_task": "block"}
    server = new["runtime"]["mcp_servers"][0]
    assert server["approval"]["mode"] == "matching"
    assert set(server["approval"]["tool_patterns"]) == {"write_file", "run_shell", "fetch_url", "exec_task"}
    assert server["tool_risk_overrides"] == [{"pattern": "exec_task", "min_scope": "POWER_USER", "dangerous": True}]
    assert new["agents"]["openminion"]["mcp_exposure"]["exclude_tools"] == ["mcp.tiny.exec_task", "mcp.tiny.run_shell"]
    assert cfg["action_policy"]["rules"] == []  # the input was not mutated
    assert "policy.yaml" not in json.dumps(new)


def test_patch_is_idempotent_and_replaces_stale_rules(config, plan):
    cfg = patchmod.load_config_dict(config)
    once = patchmod.apply_plan(cfg, plan)
    assert patchmod.apply_plan(once, plan) == once
    plan.items[2].action = "ask"  # the user loosened run_shell
    again = patchmod.apply_plan(once, plan)
    rules = {r["match"]["tool_name"]: r["mode"] for r in again["action_policy"]["rules"]}
    assert rules["mcp.tiny.run_shell"] == "ask" and len(again["action_policy"]["rules"]) == 5
    assert "mcp.tiny.run_shell" not in again["agents"]["openminion"]["mcp_exposure"]["exclude_tools"]


def test_patch_keeps_unrelated_rules_and_server_fields(config, plan):
    cfg = patchmod.load_config_dict(config)
    cfg["action_policy"]["rules"] = [{"match": {"tool_name": "mcp.other.x"}, "mode": "ask"}]
    cfg["runtime"]["mcp_servers"] = [{"name": "tiny", "env": {"A": "1"}, "cwd": "/srv"}]
    new = patchmod.apply_plan(cfg, plan)
    assert new["action_policy"]["rules"][0]["match"]["tool_name"] == "mcp.other.x"
    assert new["runtime"]["mcp_servers"][0]["env"] == {"A": "1"}


def test_rules_go_where_the_runtime_reads_them_when_the_agent_has_its_own_policy(config, plan):
    cfg = patchmod.load_config_dict(config)
    cfg["agents"]["openminion"]["action_policy"] = {"mode": "ask", "rules": []}
    new = patchmod.apply_plan(cfg, plan)
    assert len(new["agents"]["openminion"]["action_policy"]["rules"]) == 5
    assert new["action_policy"]["rules"] == []


def test_write_backup_and_parse_back_with_openminions_own_parser(config, plan):
    cfg = patchmod.load_config_dict(config)
    original = config.read_text()
    backup = patchmod.backup_and_write(config, patchmod.apply_plan(cfg, plan))
    assert backup.read_text() == original and backup.name.startswith("agents.json.bak-")
    results = patchmod.verify(config, plan)
    assert all(ok for ok, _ in results), results
    assert any("rule mcp.tiny.run_shell: expected mode 'block', parsed 'block'" in m for _, m in results)


def test_verify_notices_a_wrong_file(config, plan):
    # the file on disk does not contain the plan
    results = patchmod.verify(config, plan)
    assert not all(ok for ok, _ in results)


def test_pick_agent_errors(config):
    cfg = patchmod.load_config_dict(config)
    assert patchmod.pick_agent(cfg, None) == "openminion"
    with pytest.raises(ValueError, match="not in the config"):
        patchmod.pick_agent(cfg, "ghost")


def test_cli_dry_run_writes_nothing(config, server_command, capsys):
    before = config.read_text()
    code = main(["gate", "--trust", "--dry-run", "--config", str(config), "--"] + server_command)
    out = capsys.readouterr().out
    assert code == 0 and config.read_text() == before
    assert "exec_task" in out and "differs (stricter)" in out and "Dry run: nothing written." in out
    assert not list(config.parent.glob("*.bak-*"))


def test_cli_write_requires_approval_and_verifies(config, server_command, capsys):
    before = config.read_text()
    # no terminal and no --yes: refuses to write
    assert main(["gate", "--trust", "--config", str(config), "--"] + server_command) == 3
    assert config.read_text() == before
    assert main(["gate", "--trust", "--yes", "--config", str(config), "--"] + server_command) == 0
    assert "Verified: OpenMinion's own parser reads the new policy." in capsys.readouterr().out
    assert len(list(config.parent.glob("*.bak-*"))) == 1
    # second run: nothing to do
    assert main(["gate", "--trust", "--yes", "--config", str(config), "--"] + server_command) == 0
    assert "Nothing to write" in capsys.readouterr().out


def test_cli_asks_before_starting_an_untrusted_server(config, server_command, capsys):
    assert main(["gate", "--dry-run", "--config", str(config), "--"] + server_command) == 3
    assert "runs the server's code" in capsys.readouterr().err


def test_cli_override_and_errors(config, server_command, capsys):
    base = ["gate", "--trust", "--dry-run", "--config", str(config)]
    assert main(base + ["--override", "run_shell=ask", "--"] + server_command) == 0
    assert "run_shell: Ask: set by --override" in capsys.readouterr().out
    assert main(base + ["--override", "run_shell=maybe", "--"] + server_command) == 2
    assert main(base + ["--override", "ghost=deny", "--"] + server_command) == 2
    assert main(base + ["--"]) == 2
    assert main(["gate", "--trust", "--config", str(config.parent / "none.json"), "--"] + server_command) == 2
