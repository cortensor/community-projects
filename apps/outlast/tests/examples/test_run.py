"""The measurement: the same briefs run as a plain script, as that script in a retry loop
and as an Outlast job, with every model request counted on the wire."""

from __future__ import annotations

import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from examples.long_brief.__main__ import main
from examples.long_brief.competent import competent, step_of
from examples.long_brief.profiles import PROFILES
from examples.long_brief.run import (
    MODES,
    STATS,
    SettingsChanged,
    build_report,
    hour_for,
    render,
    run,
)
from examples.long_brief.topics import TOPICS
from outlast.chaos.flaky_provider import load_replay
from outlast.testing.stub_model import StubReply, request_kind

pytestmark = pytest.mark.slow  # real agent turns

ROOT = Path(__file__).resolve().parents[2]
PORTAL = PROFILES["stub-portal"]


def lines(out: Path) -> list[dict]:
    return [json.loads(line) for line in (out / "results.jsonl").read_text().splitlines()]


def test_every_mode_finishes_every_brief_when_nothing_fails(tmp_path):
    out = tmp_path / "run"
    report = run(PORTAL, runs=2, out=out)
    assert MODES == ("one_shot", "restart", "durable") and list(report["modes"]) == list(MODES)
    for mode in MODES:
        got = report["modes"][mode]
        assert (got["briefs"], got["completed"], got["completion_rate"]) == (2, 2, 1.0), mode
        assert got["requests_failed"] == {"429": 0, "other_4xx": 0, "5xx": 0, "no_response": 0}
        assert got["seconds"] is None  # offline: nothing is said about durations
    requests = {report["modes"][mode]["requests"] for mode in MODES}
    assert len(requests) == 1  # with nothing failing the three ways cost the same
    assert report["modes"]["durable"]["turn_attempts"] == report["modes"]["one_shot"]["turn_attempts"] == 10
    briefs = sqlite3.connect(out / "jobs.db").execute("SELECT job_key FROM briefs ORDER BY job_key").fetchall()
    assert briefs == [("brief-001",), ("brief-002",)]
    assert [(line["key"], line["mode"]) for line in lines(out)] == [
        (key, mode) for key in ("brief-001", "brief-002") for mode in MODES]
    text = (out / "report.md").read_text()
    assert "offline, stub model, Cortensor Portal preset" in text.splitlines()[0]
    assert json.loads((out / "report.json").read_text()) == report == build_report(out)
    assert render(report) == text
    assert "econds" not in text.replace("no durations", "")  # offline: not in the job store's part either


def test_behind_the_portal_preset_failures_end_the_plain_script_and_the_job_finishes(tmp_path):
    report = run(PORTAL, runs=3, out=tmp_path / "run", fail="flat:0.3", seed=1, budget=12, clock_speed=6000)
    plain, loop, job = (report["modes"][mode] for mode in MODES)
    assert job["completed"] == 3                       # the job finishes every brief
    assert plain["completed"] < 3                      # the plain script does not
    assert plain["completed"] <= loop["completed"] <= job["completed"]
    assert job["store"]["turns_not_repeated"] > 0      # turns the checkpoints did not run again
    assert job["store"]["jobs"] == {"DONE": 3}
    for got in (plain, loop, job):
        assert got["requests_failed"]["5xx"] > 0 and got["requests_failed"]["429"] == 0
    assert loop["turn_attempts"] <= 3 * 12 * 5         # the loop may use what the job may use at most
    # The same seed gives the same run: these are the numbers of seed 1.
    assert (plain["completed"], loop["completed"]) == SEED_1


SEED_1 = (1, 3)  # (plain script, script in a retry loop) briefs finished out of 3


def test_behind_the_generic_preset_openminions_own_retry_carries_the_plain_script(tmp_path):
    """The other half of the finding: with the preset every other OpenAI-compatible provider
    gets, OpenMinion sends a failed request again by itself, and the same plain script
    survives the same failure rate."""
    report = run(PROFILES["stub"], runs=2, out=tmp_path / "run", modes=("one_shot",), fail="flat:0.3", seed=1)
    plain = report["modes"]["one_shot"]
    assert plain["completed"] == 2 and plain["requests_failed"]["5xx"] > 0
    assert "offline, stub model, generic preset" in (tmp_path / "run" / "report.md").read_text().splitlines()[0]


def test_replay_gives_each_brief_one_hour_of_the_week(tmp_path):
    hours = load_replay(STATS)
    assert sorted(hour_for(i, len(hours), len(hours)) for i in range(len(hours))) == list(range(len(hours)))
    spread = [hour_for(i, 20, len(hours)) for i in range(20)]
    assert len(set(spread)) == 20 and spread == sorted(spread) and spread[0] == 0  # even steps through the week
    assert hour_for(len(hours) + 3, 2 * len(hours), len(hours)) == 3              # more briefs than hours: around again

    out = tmp_path / "run"
    run(PORTAL, runs=2, out=out, modes=("one_shot",), fail="replay")
    assert [line["hour_fail_rate"] for line in lines(out)] == [
        round(hours[hour_for(i, 2, len(hours))].fail_rate, 4) for i in range(2)]


def test_rate_limits_are_counted_apart_and_waited_out(stub, tmp_path):
    base, seen = competent(), []

    def script(body: dict) -> StubReply:
        seen.append(1)
        return StubReply(status=429, content="slow down") if len(seen) <= 4 else base(body)

    stub.script = script
    report = run(PORTAL, runs=1, out=tmp_path / "run", modes=("durable",), upstream=stub.url, clock_speed=6000)
    job = report["modes"]["durable"]
    assert job["completed"] == 1
    assert job["requests_failed"] == {"429": 4, "other_4xx": 0, "5xx": 0, "no_response": 0}
    assert job["store"]["steps"]["plan"]["attempts_total"] == 5  # four refusals waited out, then the answer


def test_a_run_leaves_the_environment_as_it_found_it(stub, tmp_path):
    before = dict(os.environ)
    stub.script = competent()
    run(PORTAL, runs=1, out=tmp_path / "run", modes=("one_shot",), upstream=stub.url)
    assert dict(os.environ) == before


def test_no_file_of_a_run_holds_the_key(stub, tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "sk-test-SECRET123")
    stub.script = competent()
    out = tmp_path / "run"
    report = run(PROFILES["groq"], runs=1, out=out, modes=("one_shot", "durable"), upstream=stub.url)
    assert report["modes"]["durable"]["completed"] == 1 and len(stub.requests) > 0
    holding = [str(path.relative_to(out)) for path in out.rglob("*") if path.is_file() and b"SECRET123" in path.read_bytes()]
    assert holding == []
    assert "live, Groq" in (out / "report.md").read_text().splitlines()[0]


def test_a_missing_key_stops_the_command_before_anything_is_sent(stub, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    out = tmp_path / "run"
    assert main(["--provider", "groq", "--upstream", stub.url, "--out", str(out)]) == 2
    assert "GROQ_API_KEY" in capsys.readouterr().err
    assert stub.requests == [] and not out.exists()


def test_a_stopped_run_says_which_folder_continues_it(tmp_path, monkeypatch, capsys):
    """Without --out the folder is named after the time, so the same command typed again
    would start a new run. The message gives the folder to pass."""
    import examples.long_brief.__main__ as cli

    def stopped(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run", stopped)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--provider", "stub-portal", "--runs", "1"]) == 130
    said = capsys.readouterr().err.strip()
    assert said.startswith("long_brief: stopped. To continue this run, add: --out runs/long_brief/")
    assert said.endswith("-stub-portal")
    assert cli.main(["--provider", "stub-portal", "--runs", "1", "--out", "mine"]) == 130
    assert capsys.readouterr().err.strip() == "long_brief: stopped. Run the same command again to continue."


def test_a_second_run_into_the_same_folder_must_have_the_same_settings(stub, tmp_path, capsys):
    stub.script = competent()
    out = tmp_path / "run"
    run(PORTAL, runs=1, out=out, modes=("one_shot",), upstream=stub.url, seed=1)
    with pytest.raises(SettingsChanged, match="seed"):
        run(PORTAL, runs=1, out=out, modes=("one_shot",), upstream=stub.url, seed=2)
    again = ["--provider", "stub-portal", "--runs", "1", "--modes", "one_shot", "--upstream", stub.url, "--out", str(out)]
    assert main([*again, "--seed", "2"]) == 2 and "seed" in capsys.readouterr().err
    asked = len(stub.requests)
    assert main(again) == 0           # the same settings: nothing is left to do
    assert len(stub.requests) == asked and len(lines(out)) == 1


def test_a_line_torn_by_a_kill_is_not_taken_for_a_result(stub, tmp_path):
    """A process killed while it writes can leave half a line at the end of a file. The
    brief it belonged to is run again, and the report is still built."""
    stub.script = competent()
    out = tmp_path / "run"
    run(PORTAL, runs=1, out=out, modes=("one_shot",), upstream=stub.url)
    whole = (out / "results.jsonl").read_text()
    (out / "results.jsonl").write_text(whole + '{"key": "brief-002", "mode": "one_sh')
    with (out / "relay.jsonl").open("a") as log:
        log.write('{"at": 1.0, "label": "one_shot:brief-0')
    report = run(PORTAL, runs=1, out=out, modes=("one_shot",), upstream=stub.url)
    assert report["modes"]["one_shot"]["briefs"] == 1 and len(lines(out)) == 1
    assert (out / "results.jsonl").read_text() == whole  # the torn line is gone, the whole one untouched


def test_fail_and_reply_shape_belong_to_the_built_in_stub_only(stub, tmp_path, capsys):
    out = tmp_path / "run"
    assert main(["--provider", "stub-portal", "--upstream", stub.url, "--fail", "replay", "--out", str(out)]) == 2
    assert "--fail" in capsys.readouterr().err and not out.exists()
    assert main(["--provider", "stub-portal", "--clock-speed", "0", "--out", str(out)]) == 2
    assert main(["--provider", "stub-portal", "--modes", "one_shot,sideways", "--out", str(out)]) == 2
    assert "sideways" in capsys.readouterr().err and not out.exists()


class Models:
    """A provider that only answers GET /v1/models."""

    def __init__(self, *ids: str) -> None:
        body = json.dumps({"object": "list", "data": [{"id": model, "object": "model"} for model in ids]}).encode()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def __enter__(self) -> Models:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_preflight_refuses_a_model_the_provider_does_not_offer(tmp_path, capsys):
    command = ["--provider", "stub-portal", "--preflight", "--out", str(tmp_path / "run")]
    with Models("other", "another") as provider:
        assert main([*command, "--upstream", provider.url]) == 2
        assert "oss-20b" in capsys.readouterr().err
    with Models("other", "oss-20b") as provider:
        assert main([*command, "--upstream", provider.url]) == 0
        assert "oss-20b" in capsys.readouterr().out
    assert not (tmp_path / "run" / "results.jsonl").exists()  # a preflight runs no brief


def test_an_interrupted_run_continues_where_it_stopped(stub, tmp_path):
    """Kill the command while the job for the second brief is in its third turn. The same
    command, run again, finishes all three briefs: nothing that had finished is run again,
    and the job goes on from its last finished turn."""
    base, asked, reached, held = competent(), [], threading.Event(), threading.Event()

    def script(body: dict) -> StubReply:
        if request_kind(body) == "entry" and TOPICS[1] in json.dumps(body):
            asked.append(step_of(body))
            if asked.count("section_2") == 2 and not held.is_set():  # the first was the plain script's
                reached.set()
                held.wait(60)
        return base(body)

    stub.script = script
    out = tmp_path / "run"
    command = [sys.executable, "-m", "examples.long_brief", "--provider", "stub-portal", "--runs", "3",
               "--modes", "one_shot,durable", "--upstream", stub.url, "--out", str(out), "--clock-speed", "6000"]
    first = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert reached.wait(120), "the run never reached the held turn"
        first.send_signal(signal.SIGKILL)
        first.wait(30)
    finally:
        held.set()
        if first.poll() is None:
            first.kill()
    assert [(line["key"], line["mode"]) for line in lines(out)] == [
        ("brief-001", "one_shot"), ("brief-001", "durable"), ("brief-002", "one_shot")]

    time.sleep(0.2)
    second = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert second.returncode == 0, second.stderr[-2000:]
    done = [(line["key"], line["mode"]) for line in lines(out)]
    assert sorted(done) == sorted((key, mode) for key in ("brief-001", "brief-002", "brief-003")
                                  for mode in ("one_shot", "durable"))
    assert len(done) == len(set(done)) == 6
    assert all(line["ok"] for line in lines(out))
    events = sqlite3.connect(out / "jobs.db").execute(
        "SELECT step, COUNT(*) FROM events WHERE job_key = 'brief-002' AND kind = 'step_done' GROUP BY step").fetchall()
    assert dict(events) == {"plan": 1, "section_1": 1, "section_2": 1, "section_3": 1, "check": 1, "save": 1}
    # brief 2's plan and first section were asked for twice in all: once by the plain script, once by the job
    assert asked.count("plan") == 2 and asked.count("section_1") == 2
    report = json.loads((out / "report.json").read_text())
    assert report["modes"]["durable"]["completed"] == 3 and report["modes"]["one_shot"]["completed"] == 3


# ---- a provider with a request allowance ---------------------------------------------------


class Moved:
    """A clock that only sleeping moves."""

    def __init__(self) -> None:
        self.at, self.slept = 2_000_000.0, 0.0

    def now(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.at += seconds
        self.slept += seconds


def sent(log: Path) -> list[float]:
    return sorted(float(line.split()[1]) for line in log.read_text().splitlines() if line.startswith("r "))


def test_a_run_paces_itself_to_the_providers_allowance(tmp_path):
    """Two briefs each way are 40 requests; the provider allows 24 in any 2 hours."""
    from outlast.testing.quota import Quota

    moved = Moved()
    quota = Quota(tmp_path / "allowance.log", ((24, 7200.0),), now=moved.now, sleep=moved.sleep)
    out = tmp_path / "run"
    report = run(PORTAL, runs=2, out=out, modes=("one_shot", "durable"), quota=quota)
    for mode in ("one_shot", "durable"):
        assert (report["modes"][mode]["completed"], report["modes"][mode]["set_aside"]) == (2, 0), mode
    times = sent(tmp_path / "allowance.log")
    assert len(times) == 40
    assert all(times[i + 24] - times[i] >= 7200.0 for i in range(len(times) - 24))  # never 25 in one window
    assert moved.slept > 0 and quota.waited == moved.slept
    assert sum(line["quota_wait"] for line in lines(out)) == pytest.approx(quota.waited)
    assert all(line["quota_refused"] == 0 for line in lines(out))
    assert report["settings"]["allowance"] == "24 requests in any 2 hours"
    assert report["quota_wait_seconds"] == pytest.approx(quota.waited)


def test_a_run_stops_when_the_allowance_has_no_room_for_hours_and_goes_on_when_it_has(tmp_path):
    from outlast.testing.quota import Quota, QuotaSpent

    moved = Moved()
    quota = Quota(tmp_path / "allowance.log", ((30, 100.0), (30, 100_000.0)), now=moved.now, sleep=moved.sleep)
    out = tmp_path / "run"
    with pytest.raises(QuotaSpent):
        run(PORTAL, runs=2, out=out, modes=("one_shot", "durable"), quota=quota)
    assert [(line["key"], line["mode"]) for line in lines(out)] == [("brief-001", "one_shot"), ("brief-001", "durable")]
    assert moved.slept < 3600  # it did not sleep the day away
    moved.at += 100_000.0
    report = run(PORTAL, runs=2, out=out, modes=("one_shot", "durable"), quota=quota)
    assert all(report["modes"][mode]["completed"] == 2 for mode in ("one_shot", "durable"))


def test_the_command_says_when_to_come_back(tmp_path, monkeypatch, capsys):
    import examples.long_brief.__main__ as cli
    from outlast.testing.quota import QuotaSpent

    def spent(*args, **kwargs):
        raise QuotaSpent(5 * 3600.0)

    monkeypatch.setattr(cli, "run", spent)
    assert cli.main(["--provider", "stub-portal", "--runs", "1", "--out", str(tmp_path / "run")]) == 3
    assert capsys.readouterr().err.strip() == (
        "long_brief: the provider's request allowance has no room for 5.0 hours. "
        "Run the same command again then to continue.")


def test_the_portal_profiles_share_one_allowance_and_the_others_have_none(tmp_path):
    from examples.long_brief.profiles import allowance_for

    portal, gemma = allowance_for(PROFILES["portal"], tmp_path), allowance_for(PROFILES["portal-gemma4"], tmp_path)
    assert portal.path == gemma.path == tmp_path / "api.cortensor.app.log"
    assert portal.limits == ((95, 7200.0), (950, 604800.0))  # under the free plan's 100 and 1,000
    assert portal.words() == "95 requests in any 2 hours and 950 in any 7 days"
    assert allowance_for(PROFILES["stub-portal"], tmp_path) is None
    assert allowance_for(PROFILES["groq"], tmp_path) is None  # depends on the plan; the free one cannot run this


def _folder(tmp_path: Path, results: list[dict], requests: list[dict]) -> Path:
    out = tmp_path / "made"
    out.mkdir()
    settings = {
        "profile": "portal", "label": "live, Cortensor Portal", "model": "oss-20b", "live": True,
        "provider": "the profile's", "runs": 3, "modes": ["one_shot"], "lean": True, "fail": "none", "seed": 1,
        "reply": "plain", "budget": 60, "clock_speed": 1.0, "turn_timeout": 900.0, "openminion": "0.1.27",
        "allowance": "95 requests in any 2 hours and 950 in any 7 days", "started": "2026-12-19",
    }
    (out / "run.json").write_text(json.dumps(settings))
    (out / "results.jsonl").write_text("".join(json.dumps(line) + "\n" for line in results))
    (out / "relay.jsonl").write_text("".join(json.dumps(line) + "\n" for line in requests))
    return out


def test_waiting_for_the_allowance_is_left_out_of_the_times_and_a_refused_brief_out_of_the_count(tmp_path):
    def brief(number: int, **more) -> dict:
        return {"key": f"brief-{number:03d}", "mode": "one_shot", "hour_fail_rate": 0.0, "ok": True, "turns_ok": 5,
                "turn_attempts": 5, "error_type": None, "quota_wait": 0.0, "quota_refused": 0, **more}

    def request(number: int, status: int) -> dict:
        return {"at": 1.0, "label": f"one_shot:brief-{number:03d}", "kind": "entry", "status": status, "error": None,
                "seconds": 20.0, "bytes_in": 44000, "bytes_out": 300}

    out = _folder(
        tmp_path,
        [brief(1, seconds=100.0), brief(2, seconds=7500.0, quota_wait=7200.0),
         brief(3, ok=False, turns_ok=1, turn_attempts=2, error_type="ProviderError", seconds=30.0, quota_refused=1)],
        [request(1, 200), {**request(1, 502), "kind": "freshness_classify"}, request(2, 200), request(2, 200),
         request(3, 200), request(3, 429)],
    )
    report = build_report(out)
    one = report["modes"]["one_shot"]
    assert (one["briefs"], one["completed"], one["set_aside"]) == (2, 2, 1)
    assert one["seconds"] == {"n": 2, "p50": 100.0, "p95": 300.0, "max": 300.0}  # 7500 less the 7200 waited
    assert one["requests"] == 4 and one["requests_failed"]["429"] == 0  # the refused brief's requests go with it
    assert one["requests_failed_by_kind"] == {"freshness_classify": 1}
    assert "| failed requests by kind | freshness_classify: 1 |" in render(report)
    assert report["quota_wait_seconds"] == 7200.0
    text = render(report)
    assert ("- Paced to the provider's request allowance: at most 95 requests in any 2 hours and 950 in any 7 days. "
            "The run waited 2.0 hours for room; that waiting is left out of the times below.") in text
    assert "- 1 brief met a refusal for the allowance (429) as a plain script and is left out of the table." in text


def test_the_record_of_the_allowance_can_be_kept_in_a_folder_of_ones_choice(tmp_path, monkeypatch):
    """Runs started from two copies of the code must still share one record."""
    import examples.long_brief.__main__ as cli

    given = {}

    def fake_run(profile, **options):
        given.update(options)
        return {"settings": {}, "modes": {}}

    monkeypatch.setattr(cli, "run", fake_run)
    monkeypatch.setattr(cli, "render", lambda report: "")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--provider", "portal", "--runs", "1", "--out", "run", "--quota-dir", str(tmp_path / "shared")]) == 0
    assert given["quota"].path == tmp_path / "shared" / "api.cortensor.app.log"
    assert cli.main(["--provider", "portal", "--runs", "1", "--out", "run"]) == 0
    assert given["quota"].path == Path("runs") / "quota" / "api.cortensor.app.log"
    assert cli.main(["--provider", "stub-portal", "--runs", "1", "--out", "run"]) == 0 and given["quota"] is None
