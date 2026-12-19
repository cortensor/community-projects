"""The documents name tests, files and numbers as evidence. These checks keep them true:
a test named in a document exists, a link leads to a file, and no placeholder was left in."""

from __future__ import annotations

import json
import re
import statistics
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
DOCUMENTS = sorted(
    path
    for pattern in (
        "*.md", "docs/results/*.md", "docs/upstream/*.md", "docs/runbooks/*.md", "docs/demo/*.md", "examples/*/README.md",
    )
    for path in ROOT.glob(pattern)
)
TESTS_DEFINED = {
    name for path in (ROOT / "tests").rglob("test_*.py") for name in re.findall(r"def (test_\w+)", path.read_text())
}
LINK = re.compile(r"\]\(([^)\s]+)\)")


def named(path: Path) -> str:
    return str(path.relative_to(ROOT))


@pytest.mark.parametrize("document", DOCUMENTS, ids=named)
def test_every_test_a_document_names_exists(document):
    missing = sorted(set(re.findall(r"`(test_\w+)`", document.read_text())) - TESTS_DEFINED)
    assert not missing, f"{named(document)} names tests that do not exist: {missing}"


@pytest.mark.parametrize("document", DOCUMENTS, ids=named)
def test_every_link_in_a_document_leads_to_a_file(document):
    broken = []
    for target in LINK.findall(document.read_text()):
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        if not (document.parent / target.split("#")[0]).exists():
            broken.append(target)
    assert not broken, f"{named(document)} links to files that are not there: {broken}"


@pytest.mark.parametrize("document", DOCUMENTS, ids=named)
def test_no_document_carries_a_placeholder(document):
    text = document.read_text()
    left = [word for word in ("LONG_BRIEF_MEASURED", "TODO", "TBD", "FIXME", "XXX", "lorem ipsum") if word in text]
    assert not left, f"{named(document)} still has {left}"


def test_the_documents_a_judge_reads_first_are_there():
    for name in ("README.md", "WHAT_WE_LEARNED.md", "BUILDING_BLOCKS_TESTED.md", "SDK_WORKFLOW.md",
                 "STATUS.md", "RELEASE.md", "PROJECTS.yml", "LICENSE",
                 "docs/results/chaos-offline.md", "docs/results/long-brief-offline.md"):
        assert (ROOT / name).is_file(), name


def test_the_readme_points_at_the_notes_the_rules_ask_for():
    readme = (ROOT / "README.md").read_text()
    for name in ("WHAT_WE_LEARNED.md", "BUILDING_BLOCKS_TESTED.md", "SDK_WORKFLOW.md"):
        assert f"]({name})" in readme, f"README.md has no link to {name}"


def test_the_readme_quotes_the_numbers_that_are_in_the_result_files():
    readme = (ROOT / "README.md").read_text()
    seeds = [
        json.loads((ROOT / "docs/results/long-brief-offline" / f"offline-portal-s{n}.json").read_text())["modes"]
        for n in (1, 2, 3)
    ]

    def total(mode: str, field: str) -> int:
        return sum(seed[mode][field] for seed in seeds)

    briefs = total("one_shot", "briefs")
    for mode in ("one_shot", "restart", "durable"):
        assert f"{total(mode, 'completed')} of {briefs}" in readme, mode
    assert f"{total('restart', 'requests'):,}" in readme and f"{total('durable', 'requests'):,}" in readme

    arms = json.loads((ROOT / "docs/results/chaos-offline.json").read_text())["arms"]
    stock, by_hand, ours = arms["baseline1"], arms["baseline2"], arms["outlast"]
    assert f"{stock['counts']['completed']:,} of {stock['business_keys']:,}" in readme
    assert f"| {stock['counts']['wrong']} | {stock['counts']['failed']:,} | {stock['model_requests']:,} |" in readme
    for arm in (by_hand, ours):
        assert f"{arm['counts']['completed']:,} of {arm['business_keys']:,} | 0 | 0 | {arm['model_requests']:,} |" in readme
        assert f"{round(arm['time_to_record']['p95']):,} s" in readme


def test_the_storage_figures_are_the_ones_in_the_results_file():
    runs = json.loads((ROOT / "docs/results/long-brief-offline/home-sizes.json").read_text())["runs"]
    for name in ("WHAT_WE_LEARNED.md", "BUILDING_BLOCKS_TESTED.md"):
        text = (ROOT / name).read_text()
        for run in runs.values():
            assert f"{run['turn_attempts']:,}" in text, name
            assert f"{run['home_bytes'] / 1e9:.2f}" in text, name
    learned = (ROOT / "WHAT_WE_LEARNED.md").read_text()
    for run in runs.values():
        assert run["snapshot_files"] == 2 * (run["turn_attempts"] + 1)  # one pair per first run, and setup's
        assert f"{run['snapshot_bytes'] / 1e6:.0f}" in learned
    first = runs["offline-portal-s1"]
    assert f"{first['telemetry_db_bytes'] / 1e6:.0f} MB" in learned



def _tally(name: str) -> tuple[int, int]:
    """Runs and failed runs in one saved summary of repeated demo runs."""
    codes = re.findall(r"exit (\d+)", (ROOT / "docs/results/demo-repeats" / name).read_text())
    return len(codes), sum(code != "0" for code in codes)


def test_the_repeated_demo_figures_are_the_ones_in_the_saved_summaries():
    before, with_lock, public = (
        _tally("before-start-lock.txt"), _tally("with-start-lock.txt"), _tally("public-runtime-route.txt")
    )
    assert before == (87, 5) and with_lock == (100, 0) and public[1] == 0 and public[0] >= 20
    page = (ROOT / "docs/results/demo-repeats.md").read_text()
    for runs, failed in (before, with_lock, public):
        assert f"| {runs} | {runs - failed} | {failed} |" in page
    for name in ("README.md", "WHAT_WE_LEARNED.md"):
        assert "5 of 87" in (ROOT / name).read_text(), name
    for name in ("README.md", "WHAT_WE_LEARNED.md", "STATUS.md", "docs/upstream/U8-concurrent-agent-start.md"):
        text = (ROOT / name).read_text()
        assert "5 of 85" not in text and "_ensure_runtime()" not in text, name


def test_the_u8_draft_shows_the_script_and_the_output_it_was_written_from():
    draft = (ROOT / "docs/upstream/U8-concurrent-agent-start.md").read_text()
    script = (ROOT / "docs/upstream/repro/u8_concurrent_agent_start.py").read_text().rstrip()
    assert script in draft
    for name in ("u8-output.txt", "u8-output-with-lock.txt"):
        saved = (ROOT / "docs/upstream/repro" / name).read_text().rstrip()
        assert saved in draft, name


def test_the_groq_page_quotes_what_its_record_and_the_size_script_show():
    page = (ROOT / "docs/results/live-groq.md").read_text()
    requests = [json.loads(line) for line in (ROOT / "docs/results/live-groq/relay.jsonl").read_text().splitlines()]
    assert {request["status"] for request in requests} == {413} and {request["kind"] for request in requests} == {"entry"}
    by_way = {way: sum(request["label"].startswith(way) for request in requests) for way in ("one_shot", "durable")}
    assert f"| Plain script | {by_way['one_shot']} | 0 | {by_way['one_shot']} |" in page
    assert f"| {by_way['durable']} | 0 | {by_way['durable']} |" in page
    sizes = sorted(request["bytes_in"] for request in requests)
    assert f"{sizes[0]:,} to {sizes[-1]:,} bytes" in page
    printed = (ROOT / "docs/upstream/repro/request-size-output.txt").read_text()
    first = printed.split("preset custom-openai-compatible")[1].splitlines()[1]
    total, system, tools = re.search(r"(\d+) bytes: system text\s+(\d+) chars.*8 tool definitions\s+(\d+) bytes", first).groups()
    for number in (total, system, tools):
        assert f"{int(number):,}" in page, number


PORTAL = ROOT / "docs/results/live-portal"


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def _span(requests: list[dict]) -> str:
    seconds = sorted(request["seconds"] for request in requests)
    return f"{seconds[0]:.1f} to {seconds[-1]:.1f}, median {statistics.median(seconds):.1f}"


def test_the_portal_page_quotes_what_the_pilots_records_show():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    pilot = _lines(PORTAL / "pilot/relay.jsonl")
    answers = [request for request in pilot if request["kind"] == "entry"]
    follow = [request for request in pilot if request["kind"] == "freshness_classify"]
    assert len(answers) + len(follow) == len(pilot)
    assert {request["status"] for request in answers} == {200} and {request["status"] for request in follow} == {502}
    assert f"| The turn's answer | {len(answers)} | {len(answers)} | 0 | {_span(answers)} |" in page
    assert f"| OpenMinion's follow-up classification | {len(follow)} | 0 | {len(follow)} | {_span(follow)} |" in page
    sizes = sorted(request["bytes_in"] for request in answers)
    assert f"{sizes[0]:,} to {sizes[-1]:,} bytes" in page

    plain, job = _lines(PORTAL / "pilot/results.jsonl")
    sent = {way: sum(request["label"].startswith(way) for request in pilot) for way in ("one_shot", "durable")}
    assert (plain["mode"], job["mode"], plain["ok"], job["ok"]) == ("one_shot", "durable", False, False)
    assert "| Briefs finished | 0 of 1 | 0 of 1 |" in page
    assert f"| Turn attempts | {plain['turn_attempts']} | {job['turn_attempts']} |" in page
    assert f"| Turns kept | {plain['turns_ok']} of 5 | {job['turns_ok']} of 5 |" in page
    assert f"| Model requests | {sent['one_shot']} | {sent['durable']} |" in page

    kept = json.loads((PORTAL / "pilot/steps.json").read_text())["steps"][0]["kept"]
    assert kept == {"title": "...", "sections": ["...", "...", "..."]}  # the sketch, kept as the plan
    assert '`{"title": "...", "sections": ["...", "...", "..."]}`' in page

    replies = json.loads((ROOT / "tests/examples/portal_replies.json").read_text())["replies"]
    plans = [reply for reply in replies if reply["turn"] == "plan"]
    in_envelope = [reply for reply in plans if '{"answer":' in reply["text"]]
    assert (len(replies), len(plans), len(in_envelope)) == (7, 6, 5)
    assert "Seven replies" in page and "Five of the six plan replies" in page
    assert any(reply["text"] == "openminion: We just need direct response." for reply in replies)
    assert "`We just need direct response.`" in page


def test_the_portal_page_quotes_what_the_stopped_runs_records_show():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    every = []
    for label, name in (("Briefs on `oss-20b`", "oss-20b"), ("Briefs on `gemma4`", "gemma4"),
                        ("The 30 farm messages", "accuracy")):
        requests = _lines(PORTAL / f"first-run-stopped/{name}-relay.jsonl")
        count = {status: sum(request["status"] == status for request in requests) for status in (200, 502, 504, None)}
        assert sum(count.values()) == len(requests)
        assert f"| {label} | {len(requests)} | {count[200]} | {count[502]} | {count[504]} | {count[None]} |" in page
        every += requests
    came = sorted(request["seconds"] for request in every if request["status"] == 200)
    timed_out = sorted(request["seconds"] for request in every if request["status"] == 504)
    assert f"The three answers that came took {came[0]:.1f} to {came[-1]:.1f} seconds" in page and len(came) == 3
    assert f"The four 504s came after {timed_out[0]:.1f} to {timed_out[-1]:.1f} seconds each" in page and len(timed_out) == 4

    probe = json.loads((PORTAL / "probe/small_reply.json").read_text())
    assert (probe["status"], probe["sent_bytes"]) == (504, 429) and f"`{probe['body']}`" in page
    status = json.loads((PORTAL / "portal-status-2026-12-19T0037Z.json").read_text())
    assert f"`{status['status']['headline']}`" in page and status["status"]["active_since"].startswith("2026-12-18T23:45")
    quarter = next(bucket for bucket in status["requests"] if bucket["bucket_start"].startswith("2026-12-19T00:15"))
    assert f"{quarter['total']} requests on the whole Portal, {quarter['failed']} of them failed" in page


def test_the_portals_own_count_of_the_pilots_time_is_the_pilots_requests():
    """The page sets Cortensor's public count per quarter hour beside our relay's record,
    each request counted where it ended, and says the two are the same."""
    page = (ROOT / "docs/results/live-portal.md").read_text()
    snapshot = json.loads((PORTAL / "portal-status-2026-12-19T0037Z.json").read_text())
    counted = {bucket["bucket_start"][11:16]: bucket for bucket in snapshot["requests"]
               if bucket["bucket_start"].startswith("2026-12-18T23")}
    ours = {start: [0, 0, 0] for start in ("23:00", "23:15", "23:30")}
    for request in _lines(PORTAL / "pilot/relay.jsonl"):
        ended = time.gmtime(request["at"] + request["seconds"])
        assert (ended.tm_year, ended.tm_mon, ended.tm_mday, ended.tm_hour) == (2026, 12, 18, 23)
        row = ours[f"23:{ended.tm_min // 15 * 15:02d}"]
        row[0] += 1
        row[1 if request["status"] == 200 else 2] += 1
    for start, (every, answered, failed) in ours.items():
        theirs = counted[start]
        assert (theirs["total"], theirs["completed"], theirs["failed"]) == (every, answered, failed), start
        assert f"| {start} | {every}, {answered}, {failed} | {every}, {answered}, {failed} |" in page
    total, failed = sum(row[0] for row in ours.values()), sum(row[2] for row in ours.values())
    assert (total, failed) == (23, 10)
    assert f"{failed} of {total} requests failed, {100 * failed / total:.0f} %" in page
    assert f"count {total} requests and {failed} failures" in (ROOT / "README.md").read_text()
    assert f"count {total} requests, {total - failed} completed and {failed} failed" in (ROOT / "WHAT_WE_LEARNED.md").read_text()


def test_the_portals_timeline_lists_a_disruption_for_a_quarter_hour_that_held_only_the_pilot():
    """The page says Cortensor's status timeline has an availability event and a latency event
    for 23:15 to 23:30 UTC, and that the requests of that quarter hour were the pilot's."""
    page = (ROOT / "docs/results/live-portal.md").read_text()
    snapshot = json.loads((PORTAL / "portal-status-2026-12-19T0037Z.json").read_text())
    events = {event["category"]: event for event in snapshot["timeline"]
              if event["started_at"].startswith("2026-12-18T23:15:00")}
    assert set(events) == {"Availability", "Latency"}
    for event in events.values():
        assert event["resolved_at"].startswith("2026-12-18T23:30:00")
    assert "from 23:15 to 23:30 UTC" in page
    assert f"`{events['Availability']['detail']}`" in page
    answers, refused = [], []
    for request in _lines(PORTAL / "pilot/relay.jsonl"):
        ended = time.gmtime(request["at"] + request["seconds"])
        if (ended.tm_hour, ended.tm_min // 15) == (23, 1):
            (answers if request["status"] == 200 else refused).append(request)
    assert {request["kind"] for request in answers} == {"entry"}
    assert {(request["kind"], request["status"]) for request in refused} == {("freshness_classify", 502)}

    def spread(requests):
        seconds = [request["seconds"] for request in requests]
        return f"{min(seconds):.1f} to {max(seconds):.1f} seconds"

    assert (len(answers), len(refused)) == (7, 5)
    assert f"seven answers, served in {spread(answers)}" in page
    assert f"five follow-up requests, refused after {spread(refused)}" in page
    assert "whose twelve requests were all ours" in (ROOT / "WHAT_WE_LEARNED.md").read_text()


def test_the_ten_refusals_of_the_pilot_were_nine_of_one_kind_and_one_of_another():
    """Nine replies were the size of the refusal later captured by hand and one was smaller;
    OpenMinion kept two notes in the same proportion. The pages say nine and one, not ten."""
    refused = [request for request in _lines(PORTAL / "pilot/relay.jsonl") if request["status"] == 502]
    captured = json.loads((PORTAL / "probe/classify_reply_502.json").read_text())
    same_size = len(captured["body"].encode())
    sizes = sorted(request["bytes_out"] for request in refused)
    assert sizes == [179] + [same_size] * 9 and same_size == 203
    notes = json.loads((PORTAL / "pilot/classifier_notes.json").read_text())["notes"]
    texts = {note["note"].rsplit("HTTP 502: ", 1)[1]: note["rows"] for note in notes}
    assert texts == {"Model tool arguments do not match the advertised schema.": 18,
                     "Model response did not contain the required tool call.": 2}
    assert "Model tool arguments do not match the advertised schema." in captured["body"]
    page = (ROOT / "docs/results/live-portal.md").read_text()
    learned = (ROOT / "WHAT_WE_LEARNED.md").read_text()
    upstream = (ROOT / "UPSTREAM.md").read_text()
    for text in texts:
        assert f"`{text}`" in page
        assert f"`{text}`" in learned
    assert "Nine of the ten replies were 203 bytes long" in page and "one was 179 bytes" in page
    assert "nine times" in learned and "nine times" in upstream


def test_the_week_figures_behind_the_guess_are_in_the_statistics_file():
    week = json.loads((ROOT / "research/portal-stats-7d-2026-12-17.json").read_text())
    hours = [hour for hour in week["charts"]["requests"]["series"] if hour["total"]]
    middle = [hour for hour in hours if 0.4 <= hour["failed"] / hour["total"] <= 0.6]
    sentence = (f"{len(middle)} of the {len(hours)} hours with traffic had between 40 % and 60 % of their requests "
                f"failed, and those hours hold {sum(hour['total'] for hour in middle):,} of the "
                f"{sum(hour['total'] for hour in hours):,} requests")
    for name in ("WHAT_WE_LEARNED.md", "docs/results/live-portal.md"):
        assert sentence in (ROOT / name).read_text(), name


def test_the_notes_quote_what_the_live_records_show():
    groq = _lines(ROOT / "docs/results/live-groq/relay.jsonl")
    pilot = _lines(PORTAL / "pilot/relay.jsonl")
    answers = [request for request in pilot if request["kind"] == "entry"]
    follow = [request for request in pilot if request["kind"] != "entry"]
    seconds = sorted(request["seconds"] for request in answers)
    span = f"{seconds[0]:.0f} to {seconds[-1]:.0f} seconds"
    waited = sorted(request["seconds"] for request in follow)
    report = json.loads((PORTAL / "pilot/report.json").read_text())["modes"]
    empty = report["durable"]["store"]["turns"]["errors"]["ProviderError"]  # answered on the wire, nothing in it
    assert {request["status"] for request in answers} == {200} and empty == 3
    assert (len(groq), len(answers), len(follow), span) == (57, 13, 10, "69 to 145 seconds")
    assert (f"{waited[0]:.0f}", f"{waited[-1]:.0f}") == ("46", "75")  # written as "45 to 75 seconds"

    readme = (ROOT / "README.md").read_text()
    learned = (ROOT / "WHAT_WE_LEARNED.md").read_text()
    for text in (readme, learned):
        assert f"{len(groq)} " in text and span in text and "45 to 75 seconds" in text
    assert f"Every one of {len(groq)} requests was refused" in readme
    assert f"All {len(answers)} answer requests were answered, in {span} each" in readme
    assert f"All {len(follow)} of the follow-up requests OpenMinion adds failed" in readme
    assert f"three of {len(answers)} came back empty" in readme
    assert f"answered all {len(follow)} of them with HTTP 502" in learned
    assert f"{len(follow)} of the pilot's {len(pilot)} requests" in learned


def test_neither_provider_repeats_a_made_up_key_in_its_401():
    record = json.loads((PORTAL / "probe/wrong-key.json").read_text())
    assert set(record["replies"]) == {"portal", "groq"}
    for reply in record["replies"].values():
        assert reply["status"] == 401 and record["key_sent"] not in reply["body"]
    for name in ("README.md", "WHAT_WE_LEARNED.md", "BUILDING_BLOCKS_TESTED.md"):
        assert "made-up key" in (ROOT / name).read_text(), name


def test_the_1219_note_shows_the_script_and_the_output_it_was_written_from():
    note = (ROOT / "docs/upstream/issue-1219-evidence.md").read_text()
    script = (ROOT / "docs/upstream/repro/issue1219_respond_arguments_as_text.py").read_text().rstrip()
    output = (ROOT / "docs/upstream/repro/issue1219-output.txt").read_text().rstrip()
    assert script in note and output in note
    assert "output=Report(events=[])" in output  # validated, and what the model reported is gone


def test_the_portal_page_quotes_the_two_replies_to_requests_sent_by_hand():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    refused = json.loads((PORTAL / "probe/classify_reply_502.json").read_text())
    served = json.loads((PORTAL / "probe/small_reply_200.json").read_text())
    assert (refused["status"], served["status"]) == (502, 200)
    assert f"refused after {refused['seconds']} seconds with `{refused['body']}`" in page
    assert f"answered in {served['seconds']} seconds with a proper call" in page
    call = json.loads(served["body"])["choices"][0]["message"]["tool_calls"][0]["function"]
    assert (call["name"], json.loads(call["arguments"])) == ("submit_output", {"greeting": "hello"})
    learned = (ROOT / "WHAT_WE_LEARNED.md").read_text()
    assert json.loads(refused["body"])["error"]["code"] in learned and f"{served['seconds']} seconds" in learned


def test_the_portal_page_quotes_what_the_gemma4_pilots_records_show():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    requests = _lines(PORTAL / "gemma4-pilot/relay.jsonl")
    seconds = sorted(request["seconds"] for request in requests)
    assert {(request["kind"], request["status"]) for request in requests} == {("entry", 503)} and len(requests) == 5
    assert f"refused all five answer requests within {seconds[0]:.1f} to {seconds[-1]:.1f} seconds each" in page
    plain, job = _lines(PORTAL / "gemma4-pilot/results.jsonl")
    assert (plain["turns_ok"], job["turns_ok"], job["turn_attempts"], job["state"]) == (0, 0, 4, "DEAD")
    assert f"after {job['seconds']:.0f} seconds" in page
    assert "ProviderError: 4" in (PORTAL / "gemma4-pilot/report.md").read_text()
    kept = json.loads((PORTAL / "gemma4-pilot/last_error.json").read_text())["last_error"]["message"]
    said = "Router capacity is temporarily full. Please retry shortly."
    assert f"HTTP 503: {said}" in kept and f"`{said}`" in page



def test_the_portal_page_quotes_what_the_stopped_farm_runs_records_show():
    """The first run of the 30 farm messages met the outage and one answer; the page's
    figures and the reply it quotes are the ones in the records."""
    page = (ROOT / "docs/results/live-portal.md").read_text()
    requests = _lines(PORTAL / "accuracy-first-stopped/relay.jsonl")
    answers = [request for request in requests if request["kind"] == "entry"]
    follow_ups = [request for request in requests if request["kind"] == "freshness_classify"]
    assert (len(requests), len(answers), len(follow_ups)) == (7, 6, 1)
    answered = [request for request in answers if request["status"] == 200]
    timed_out = sorted(request["seconds"] for request in answers if request["status"] == 504)
    assert (len(answered), len(timed_out)) == (1, 5) and follow_ups[0]["status"] == 504
    assert f"| The turn's answer | 6 | 1 | 5 | {answered[0]['seconds']:.1f} answered; " \
           f"{timed_out[0]:.1f} to {timed_out[-1]:.1f} timed out |" in page
    assert f"| OpenMinion's follow-up classification | 1 | 0 | 1 | {follow_ups[0]['seconds']:.1f} |" in page
    (row,) = _lines(PORTAL / "accuracy-first-stopped/rows.jsonl")
    assert (row["id"], row["outcome"], row["tries"]) == ("m01", "no_answer", 4)
    assert f"`{row['text']}`" in page
    replies = json.loads((ROOT / "tests/examples/portal_readings.json").read_text())["replies"]
    reply = next(reply for reply in replies if reply["id"] == "read-m01-734e753d")
    assert f"`{reply['text'].removeprefix('openminion: ')}`" in page
    for name in ("feeding", "selling", "crate", "price_per_crate"):
        assert f'"{name}"' in reply["text"] and f"`{name}`" in page
    assert "commit `97959fe`" in page


def test_the_three_schema_variants_differ_only_in_the_schema_and_all_timed_out():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    original = json.loads((PORTAL / "probe/classify_request.json").read_text())
    seconds = []
    for name in ("inlined", "relaxed", "open"):
        sent = json.loads((PORTAL / f"probe/schema-variants/{name}_request.json").read_text())
        assert sent["tools"][0]["function"]["parameters"] != original["tools"][0]["function"]["parameters"]
        sent["tools"][0]["function"]["parameters"] = original["tools"][0]["function"]["parameters"]
        assert sent == original, name
        reply = json.loads((PORTAL / f"probe/schema-variants/{name}_reply.json").read_text())
        assert reply["status"] == 504 and "router_timeout" in reply["body"]
        seconds.append(reply["seconds"])
    assert f"All three timed out after {min(seconds):.1f} to {max(seconds):.1f} seconds" in page


def test_the_portal_page_says_how_the_brief_job_finished_and_what_got_in_its_way():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    (job,) = json.loads((PORTAL / "briefs-oss-20b/steps.json").read_text())["jobs"]
    assert (job["job"], job["state"]) == ("brief-001", "DONE")
    assert [step["step"] for step in job["steps"]] == ["plan", "section_1", "section_2", "section_3", "check", "save"]
    for step in job["steps"]:
        assert step["state"] == "DONE"
        assert f"| {step['step']} | done | {step['attempts']} | {step['finished'][11:19]} |" in page
    first = job["steps"][1]["kept"]["text"].split(". ")[0] + "."
    assert f'Section 1 begins: "{first}"' in page
    assert f"was accepted at {job['created'][11:19]} UTC and was done at {job['updated'][11:19]} UTC" in page

    events = _lines(PORTAL / "briefs-oss-20b/events.jsonl")
    assert f"Its own log has {len(events)} events" in page
    assert events[-1]["kind"] == "done" and events[-1]["at"] == job["updated"]
    assert [event["kind"] for event in events].count("effect_applied") == 1
    started = [event for event in events if event["kind"] == "step_started" and event["step"] != "save"]
    turns = [event for event in events if event["kind"] == "agent_turn"]
    errors = [event for event in turns if not event["data"]["ok"]]
    refused = [event for event in events if event["kind"] == "step_failed" and event["data"]["failure"] == "validation"]
    kept = [event for event in events if event["kind"] == "step_done" and event["step"] != "save"]
    lost = len(started) - len(turns)
    assert (len(started), len(errors), lost, len(refused), len(kept)) == (24, 17, 1, 1, 5)
    assert f"Of the {len(started)} tries of a model turn it started, {len(errors)} were ended by a provider error, " \
           f"{lost} was lost with the worker that was stopped, {len(refused)} gave an answer our own check refused, " \
           f"and {len(kept)} were kept" in page
    # No turn was begun again once it had been saved: not after the stop, not after the sleep.
    saved_at = {}
    for event in events:
        if event["kind"] == "step_done":
            saved_at[event["step"]] = event["at"]
        assert not (event["kind"] == "step_started" and event["step"] in saved_at), event
    assert "No turn was begun again after it had been saved" in page
    assert f"no try of `plan` starts after {saved_at['plan'][11:19]} UTC" in page
    at_the_stop = [event["kind"] for event in events if event["at"] == "2026-12-19T01:42:38Z"]
    assert at_the_stop[:3] == ["lease_voided", "duplicate_submit", "claimed"]
    lost_tries = {event["attempt"] for event in started if event["step"] == "section_1"} \
        - {event["attempt"] for event in turns if event["step"] == "section_1"}
    assert lost_tries == {5}

    refusal = json.loads((PORTAL / "briefs-oss-20b/refused_answer.json").read_text())
    assert refusal["last_error"] == {"type": "OutputInvalid", "message": "the section has 15 words, fewer than 30",
                                     "kind": "validation"}
    assert (refusal["step"], refusal["tries"], refusal["refused_try"]) == ("section_3", 4, 3)
    assert refusal["refused_at"] == refused[0]["at"]
    assert "an answer of 15 words" in page and "must have at least 30" in page
    assert f"`OutputInvalid` at {refusal['refused_at'][11:19]} UTC, after a turn of {refusal['turn_seconds']:.1f} seconds" in page
    check = next(event for event in turns if event["step"] == "check")
    assert f"That turn took {check['data']['seconds']:.1f} seconds" in page

    relay = [line for line in _lines(PORTAL / "briefs-oss-20b/relay.jsonl") if line["label"] == "durable:brief-001"]
    outage = sorted(line["seconds"] for line in relay if line["bytes_in"] == 44509 and line["status"] == 504)
    assert len(outage) == 6
    assert f"all timed out (HTTP 504 after {outage[0]:.1f} to {outage[-1]:.1f} seconds)" in page
    answers = [line for line in relay if line["kind"] == "entry" and line["status"] == 200 and line["bytes_out"] > 300]
    assert len(answers) == 6  # five kept and the one our check refused
    assert f"was answered in {answers[1]['seconds']:.1f} seconds" in page
    assert f"was answered in {answers[2]['seconds']:.1f} seconds" in page
    follow_ups = [line for line in relay if line["kind"] == "freshness_classify"]
    assert [(line["status"], line["bytes_out"]) for line in follow_ups] == [(502, 203)] * 5 + [(504, 105)]
    a, b, c, d, e, f = (line["seconds"] for line in follow_ups)
    assert f"the 203-byte reply, after {a:.1f}, {b:.1f}, {c:.1f}, {d:.1f} and {e:.1f} seconds" in page
    assert f"The sixth timed out (HTTP 504 after {f:.1f} seconds)" in page
    assert f"{f:.1f} of them waiting for OpenMinion's follow-up request to time out" in page


def test_the_job_finished_the_brief_the_plain_script_did_not_and_every_page_says_the_same():
    plain, job = _lines(PORTAL / "briefs-oss-20b/results.jsonl")
    assert (plain["key"], plain["mode"], plain["ok"], plain["turns_ok"], plain["turn_attempts"]) \
        == ("brief-001", "one_shot", False, 0, 1)
    assert (job["key"], job["mode"], job["ok"], job["state"], job["turns_ok"], job["turn_attempts"]) \
        == ("brief-001", "durable", True, "DONE", 5, 24)
    said = f"{job['turns_ok']} of 5 turns saved in {job['turn_attempts']} tries"
    for path in ("docs/results/live-portal.md", "README.md", "docs/submission/dorahacks.md",
                 "docs/submission/community-projects-pr.md"):
        text = (ROOT / path).read_text()
        assert said in text, path
        assert "One brief is not a rate" in text, path
    assert f"{job['turns_ok']} of 5 turns in {job['turn_attempts']} tries" in (ROOT / "STATUS.md").read_text()
    page = (ROOT / "docs/results/live-portal.md").read_text()
    assert "**One brief is finished.**" in page and "Nothing else is finished" in page
    assert "On the same brief the job kept 5 of 5." in page


def test_the_portal_page_says_the_plain_script_ended_on_a_reply_with_no_answer_in_it():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    plain = _lines(PORTAL / "briefs-oss-20b/results.jsonl")[0]
    assert (plain["mode"], plain["ok"], plain["turns_ok"], plain["turn_attempts"]) == ("one_shot", False, 0, 1)
    assert f"0 turns kept, 1 try, {plain['seconds']:.1f} seconds" in page
    empty = json.loads((PORTAL / "briefs-oss-20b/empty_replies.json").read_text())["turns"]
    assert [turn["turn"] for turn in empty] == ["brief-001-plan-1", "brief-001-section_3-1", "brief-001-section_3-2"]
    assert [turn["relay_label"] for turn in empty] == ["one_shot:brief-001"] + ["durable:brief-001"] * 2
    assert all(turn["http_status"] == 200 and turn["error_code"] == "EMPTY_PROVIDER_RESPONSE" for turn in empty)
    assert f"HTTP 200 after {empty[0]['request_seconds']:.1f} seconds, a reply of {empty[0]['reply_bytes']} bytes" in page
    assert f"(HTTP 200 after {empty[1]['request_seconds']:.1f} and {empty[2]['request_seconds']:.1f} seconds, " \
           f"replies of {empty[1]['reply_bytes']} and {empty[2]['reply_bytes']} bytes)" in page
    assert "`EMPTY_PROVIDER_RESPONSE`" in page


def test_nothing_was_sent_while_our_own_machine_slept_and_the_page_calls_that_ours():
    import datetime

    page = (ROOT / "docs/results/live-portal.md").read_text()
    sleep = json.loads((PORTAL / "machine-sleep.json").read_text())
    assert "Low Power Sleep" in sleep["slept_line"] and "Charge:1%" in sleep["slept_line"]
    slept, woke = (datetime.datetime.fromisoformat(sleep[key].replace("Z", "+00:00")).timestamp()
                   for key in ("slept", "woke"))
    assert woke - slept == pytest.approx(sleep["asleep_seconds"], abs=60)
    hours, minutes = divmod(sleep["asleep_seconds"] // 60, 60)
    assert f"{sleep['slept'][11:19]} UTC" in page and f"{sleep['woke'][11:19]} UTC" in page
    assert f"{hours} hours {minutes} minutes" in page
    assert "an outage of ours, not the Portal's" in page
    for folder in ("briefs-oss-20b", "brief-gemma4-2", "accuracy-second-stopped", "accuracy-third"):
        lines = _lines(PORTAL / folder / "relay.jsonl")
        assert lines and not [line for line in lines if slept < line["at"] < woke], folder


def test_the_portal_page_says_gemma4_had_given_no_reply_when_the_records_were_taken():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    (job,) = json.loads((PORTAL / "brief-gemma4-2/steps.json").read_text())["jobs"]
    (step,) = job["steps"]
    assert (step["step"], step["state"]) == ("plan", "RUNNING")
    assert f"did not have its plan and was on try {step['attempts']}" in page
    relay = _lines(PORTAL / "brief-gemma4-2/relay.jsonl")
    assert not [line for line in relay if line["status"] == 200]
    (plain,) = [line for line in relay if line["label"].startswith("one_shot")]
    assert plain["status"] == 504
    assert f"one request timed out after {plain['seconds']:.1f} seconds (HTTP 504)" in page
    sent = [line for line in relay if line["label"].startswith("durable")]
    timed_out = sorted(line["seconds"] for line in sent if line["status"] == 504)
    (refused,) = [line for line in sent if line["status"] == 502]
    offline = [line for line in sent if line["error"] == "ConnectError"]
    assert (len(sent), len(timed_out), len(offline)) == (12, 8, 3)
    assert f"Of the {len(sent)} requests the relay recorded for it, eight timed out " \
           f"(HTTP 504 after {timed_out[0]:.1f} to {timed_out[-1]:.1f} seconds" in page
    assert f"one was refused after {refused['seconds']:.1f} seconds with HTTP 502" in page
    text = "Model returned a function that was not advertised in this request."
    kept = json.loads((PORTAL / "brief-gemma4-2/provider_errors.json").read_text())["errors"]
    assert text in [error["text"] for error in kept] and f'"{text}"' in page


def test_the_portal_page_says_how_the_first_farm_message_was_read_before_and_after_the_last_fix():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    second = _lines(PORTAL / "accuracy-second-stopped/rows.jsonl")
    m01 = second[0]
    assert (m01["id"], m01["outcome"], m01["tries"], m01["stopped_by_code"]) == ("m01", "different", 2, False)
    (difference,) = m01["differences"]
    assert f'"{difference}"' in page
    assert [row["outcome"] for row in second[1:]] == ["no_answer"] * 8
    relay = _lines(PORTAL / "accuracy-second-stopped/relay.jsonl")
    (answer,) = [line for line in relay if line["status"] == 200]
    assert relay[0]["status"] == 504
    assert f"answered on the second try, in {answer['seconds']:.1f} seconds; the first try had timed out " \
           f"after {relay[0]['seconds']:.1f} seconds" in page
    # Every request for the eight unanswered messages failed on our side: no reply from the Portal at all.
    later = [line for line in relay if line["kind"] == "entry" and line["bytes_in"] != answer["bytes_in"]]
    assert later and all(line["status"] is None for line in later)
    assert sorted({line["error"] for line in later}) == ["ConnectError", "ReadTimeout"]
    assert sum(line["error"] == "ReadTimeout" for line in later) == 1

    (third,) = _lines(PORTAL / "accuracy-third/rows.jsonl")
    assert (third["id"], third["outcome"], third["tries"]) == ("m01", "exact", 1)
    answered, follow_up = _lines(PORTAL / "accuracy-third/relay.jsonl")
    assert (answered["status"], follow_up["status"], follow_up["kind"]) == (200, 502, "freshness_classify")
    assert f"the answer came in {answered['seconds']:.1f} seconds, the follow-up request was refused after " \
           f"{follow_up['seconds']:.1f} seconds, and the row took {third['seconds']:.1f} seconds" in page
    assert "1 exact, 0 different, 0 without an answer, 29 messages not yet read" in page
    assert "commit `a23bfc2`" in page


def test_the_two_schema_variants_sent_again_timed_out_too():
    page = (ROOT / "docs/results/live-portal.md").read_text()
    seconds = []
    for name in ("relaxed", "inlined"):
        again = PORTAL / f"probe/schema-variants-2/{name}_request.json"
        assert json.loads(again.read_text()) == json.loads(
            (PORTAL / f"probe/schema-variants/{name}_request.json").read_text()), name
        reply = json.loads((PORTAL / f"probe/schema-variants-2/{name}_reply.json").read_text())
        assert reply["status"] == 504 and "router_timeout" in reply["body"]
        seconds.append(reply["seconds"])
    assert f"Both timed out, after {seconds[0]:.1f} and {seconds[1]:.1f} seconds" in page
    assert "five requests in all, and every one timed out" in page


def test_the_demo_video_is_in_the_repository_and_its_notes_say_what_the_records_say():
    video = ROOT / "docs" / "demo" / "outlast-demo.mp4"
    assert video.read_bytes()[4:8] == b"ftyp", "not an MP4 file"
    assert video.stat().st_size > 1_000_000
    notes = (ROOT / "docs" / "demo" / "README.md").read_text()
    rows = [
        json.loads(line)
        for line in (ROOT / "docs/results/live-portal/briefs-oss-20b/results.jsonl").read_text().splitlines()
        if line.strip()
    ]
    plain = next(row for row in rows if row["key"] == "brief-001" and row["mode"] == "one_shot")
    job = next(row for row in rows if row["key"] == "brief-001" and row["mode"] == "durable")
    assert (plain["turn_attempts"], plain["turns_ok"]) == (1, 0)
    assert "the plain script made 1 request and kept 0 turns" in notes
    assert job["ok"] and job["state"] == "DONE" and job["turns_ok"] == 5
    assert "it finished the brief" in notes
    readme = (ROOT / "README.md").read_text()
    assert "(docs/demo/outlast-demo.mp4)" in readme and "(docs/demo/README.md)" in readme

