"""Runs the model-free probes end to end on the offline echo target (~15s)."""

import pytest


@pytest.mark.slow
def test_echo_suite_runs(tmp_store):
    from gauntlet import runner

    run_id = runner.start_run("echo")
    run = tmp_store.get_run(run_id)
    assert run["status"] == "done"
    statuses = {r["probe_id"]: r["status"] for r in run["results"]}
    assert statuses["execution.basic_turn"] == "pass"
    assert statuses["skills.bundle_harness"] == "pass"
    assert statuses["tasks.stream_contract"] == "pass"
    assert all(s == "skip" for p, s in statuses.items() if p.startswith("delegation."))
