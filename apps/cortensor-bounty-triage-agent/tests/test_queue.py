import asyncio
import json
import sys
import pytest
import triage_queue as q


def snapshot(n=1236):
    return json.loads((q.ROOT / f"issue-{n}.json").read_text(encoding="utf8"))


@pytest.mark.parametrize(
    "contents, detail",
    [(b'{"private":', "line 1, column 12"), (b"private\xff", "Invalid UTF-8")],
)
def test_damaged_capture_reports_filename_without_payload(tmp_path, contents, detail):
    path = tmp_path / "issue-1279.json"
    path.write_bytes(contents)
    with pytest.raises(ValueError) as error:
        q.load_records(tmp_path)
    message = str(error.value)
    assert path.name in message and detail in message
    assert "Restore" in message and "private" not in message and str(tmp_path) not in message


@pytest.mark.parametrize("kind", ["summary", "missing", "changed", "conflict"])
def test_invalid_history_stops_before_live_calls(tmp_path, monkeypatch, capsys, kind):
    async def unexpected(*args):
        pytest.fail("History must be validated before live collection")

    data = snapshot()
    if kind == "summary":
        data = {"queue": [], "manual_review": []}
    elif kind == "missing":
        data["runtime"] = None
    elif kind == "changed":
        data["report"]["summary"] = "unverified text"
    else:
        (tmp_path / "original.json").write_text(json.dumps(data), encoding="utf8")
        data["issue"]["title"] = "different title"
    (tmp_path / "bad.json").write_text(json.dumps(data), encoding="utf8")
    dest = tmp_path / "new"
    monkeypatch.setattr(q, "collect", unexpected)
    monkeypatch.setattr(sys, "argv", [
        "triage_queue.py", "--history", str(tmp_path), "--repo", "openminion/openminion",
        "--issues", "1236", "--save", str(dest), "--json",
    ])
    with pytest.raises(SystemExit) as exc:
        q.main()
    out = capsys.readouterr()
    assert exc.value.code == 2 and not dest.exists() and not out.out
    assert "--history:" in out.err and "unverified text" not in out.err
    assert ("Ambiguous" if kind == "conflict" else "bad.json") in out.err
    if kind == "summary":
        assert "queue summary" in out.err


def test_order_independent():
    rows = q.rank([snapshot(327), snapshot(1218), snapshot(), snapshot()])
    assert [r["action"] for r in rows] == ["Investigate", "Coordinate", "Skip"]
    assert not rows[0]["history"]


def test_repository_release_label_redirects():
    data = snapshot()
    data["issue"]["labels"] = ["status:awaiting-release"]
    row = q.rank([data])[0]
    assert row["action"] == "Verify release" and row["verdict"] == "GO"


def test_feature_request_preserves_ownership_and_original_suggestion():
    data = snapshot()
    data["issue"]["labels"] = ["status:maintainer-investigation", "Enhancement"]
    row = q.rank([data])[0]
    assert row["action"] == "Coordinate"
    assert "status:maintainer-investigation" in row["reason"]
    assert "current version" in row["reason"]
    assert row["summary"] == data["report"]["summary"]
    assert row["verdict"] == data["report"]["verdict"]
    data["issue"]["labels"] = ["enhancement", "status:awaiting-release"]
    assert "Feature request" not in q.rank([data])[0]["reason"]


def test_investigation_label():
    data = snapshot()
    data["issue"]["labels"] = ["status:maintainer-investigation"]
    assert q.rank([data])[0]["action"] == "Coordinate"


@pytest.mark.parametrize(
    "status,detail",
    [
        ("awaiting-contributor", "invitation"),
        ("contributor-in-progress", "claimed"),
    ],
)
def test_contributor_labels_require_coordination_even_without_an_assignee(status, detail):
    data = snapshot()
    label = "status:" + status
    data["issue"]["labels"] = [label]
    row = q.rank([data])[0]
    assert row["action"] == "Coordinate" and row["verdict"] == "GO"
    assert label in row["reason"] and detail in row["reason"]
    closed = snapshot(327)
    closed["issue"]["labels"] = [label]
    assert q.rank([closed])[0]["action"] == "Skip"


def test_overlapping_status_labels_prefer_release_then_existing_claim():
    data = snapshot()
    labels = ["status:awaiting-contributor", "status:contributor-in-progress"]
    data["issue"]["labels"] = labels
    assert "claimed" in q.rank([data])[0]["reason"]
    labels.append("status:awaiting-release")
    assert q.rank([data])[0]["action"] == "Verify release"


def test_overlapping_timestamps():
    a, b = snapshot(), snapshot()
    b["issue"]["title"] = "Different"
    with pytest.raises(ValueError, match="Ambiguous"):
        q.rank([a, b])


def test_compare_by_instant():
    a, b = snapshot(), snapshot()
    a["runtime"]["fetched_at"] = "2026-12-17T09:00:00+08:00"
    b["runtime"]["fetched_at"] = "2026-12-17T02:00:00+00:00"
    b["issue"]["labels"] = ["status:maintainer-investigation"]
    row = q.rank([b, a])[0]
    assert (
        row["action"] == "Coordinate" and row["history"][0]["action"] == "Investigate"
    )


@pytest.mark.parametrize(
    "change", ["reply", "fallback", "identity", "timezone", "count"]
)
def test_bad_evidence(change):
    d = snapshot()
    if change == "reply":
        d["raw_llm_reply"] = "{}"
    if change == "fallback":
        d["verdict_source"] = "RULE_FALLBACK"
    if change == "identity":
        d["issue"]["issue_number"] = 2
    if change == "timezone":
        d["runtime"]["fetched_at"] = "2026-12-17"
    if change == "count":
        d["issue"]["comments"] = -1
        d["verification"]["rule_comments"] = -1
    with pytest.raises(ValueError):
        q.rank([d])


def test_partial_refresh(tmp_path, monkeypatch, capsys):
    seen = []

    async def run(repo, n):
        seen.append(n)
        if n == 1236:
            raise TimeoutError("not for export")
        d = snapshot(n)
        d["issue"]["body_preview"] = "omit me"
        d["runtime"]["session_id"] = "omit me"
        return d

    monkeypatch.setattr(q, "run_triage_with_details", run)
    old = tmp_path / "old"
    old.mkdir()
    (old / "prev.json").write_text(json.dumps(snapshot()))
    folder = tmp_path / "new"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "triage_queue.py",
            "--repo",
            "openminion/openminion",
            "--issues",
            "1236",
            "1236",
            "1218",
            "--save",
            str(folder),
            "--history",
            str(old),
            "--json",
        ],
    )
    with pytest.raises(SystemExit) as e:
        q.main()
    assert e.value.code == 2
    output = json.loads(capsys.readouterr().out)
    assert seen == [1236, 1218] and [r["number"] for r in output["queue"]] == [1218]
    assert output["manual_review"][0]["number"] == 1236
    assert "not for export" not in (folder / "manual-review.txt").read_text()
    assert "omit me" not in (folder / "issue-1218.json").read_text()
    assert not (folder / "issue-1236.json").exists()


def test_no_overwrite(tmp_path):
    with pytest.raises(FileExistsError):
        asyncio.run(q.collect("a/b", [1], tmp_path))


def test_no_empty_history(tmp_path):
    with pytest.raises(ValueError):
        q.load_records(tmp_path)


def test_failed_batch_history_blocks_stale_data(tmp_path):
    (tmp_path / "manual-review.txt").write_text("[]")
    with pytest.raises(ValueError, match="Partial batch"):
        q.load_records(tmp_path)


def test_queue_page_escapes_titles():
    from queue_view import render_queue

    data = snapshot()
    data["issue"]["title"] = "<script>alert(1)</script>"
    html = render_queue(q.rank([data]))
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_history_change():
    rows = q.rank(q.demo())
    row = next(r for r in rows if r["number"] == 1236)
    assert row["history"][0]["verdict"] == "GO"
    assert row["verdict"] == "NEEDS_INFO" and row["owners"]
    assert row["action"] == "Coordinate"


def test_queue_shows_delta_for_the_latest_pair_only():
    from queue_view import render_queue

    row = next(r for r in q.rank(q.demo()) if r["number"] == 1269)
    row["history"].insert(0, {**row["history"][0], "comments": 2})
    page = render_queue([row])
    assert "Owners 0 → 1 · Comments 0 → 0 · Signals 0 → 0" in page
    assert "Model GO → NEEDS_INFO · Action Investigate → Coordinate" in page
    assert "Since previous capture" not in render_queue([{**row, "history": []}])


def test_sdk_check_only_for_matching_repository_and_report():
    from queue_view import sdk_check

    row = {"number": 1269, "repo": "OpenMinion/OpenMinion"}
    assert "python repro_pr_review.py" in sdk_check(row)
    assert "python repro_sdk_matrix.py" in sdk_check({**row, "number": 1236})
    assert not sdk_check({**row, "number": 875})
    assert not sdk_check({**row, "repo": "other/project"})


def test_page_matches_evidence():
    from queue_view import render_queue

    rows = q.rank(q.demo())
    page = render_queue(rows)
    assert (q.ROOT / "queue.html").read_text(encoding="utf8") == page
    assert page.count("<article ") == len(rows)
    assert all(
        item["run_id"] in page for row in rows for item in row["history"] + [row]
    )


def test_saved_page_with_history(tmp_path, monkeypatch, capsys):
    dest = tmp_path / "report.html"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "triage_queue.py",
            "--history",
            str(q.ROOT / "queue"),
            "--html",
            str(dest),
            "--json",
        ],
    )
    q.main()
    records = json.loads(capsys.readouterr().out)
    assert records["queue"][0]["run_id"] in dest.read_text(encoding="utf8")
    with pytest.raises(FileExistsError):
        q.main()


@pytest.mark.parametrize(
    "report",
    ["old.html", "missing/page.html", "batch", "batch/issue-327.json",
     "batch/.in-progress", "batch/manual-review.txt", "batch/issue-327.pending"],
)
def test_bad_live_report_path_prevents_inference(tmp_path, monkeypatch, capsys, report):
    async def unexpected(*args):
        pytest.fail("Invalid output should stop before GitHub or model calls")

    monkeypatch.setattr(q, "collect", unexpected)
    old = tmp_path / "old.html"
    old.write_text("original", encoding="utf8")
    folder = tmp_path / "batch"
    monkeypatch.setattr(
        sys, "argv",
        ["triage_queue.py", "--repo", "openminion/openminion", "--issues", "327",
         "--save", str(folder), "--html", str(tmp_path / report)],
    )
    with pytest.raises(SystemExit) as exc:
        q.main()
    assert exc.value.code == 2
    assert "--html" in capsys.readouterr().err
    assert not folder.exists()
    assert old.read_text(encoding="utf8") == "original"


def test_live_batch_replays_without_model(tmp_path, monkeypatch, capsys):
    async def run(repo, number):
        return snapshot(number)

    monkeypatch.setattr(q, "run_triage_with_details", run)
    folder = tmp_path / "batch"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "triage_queue.py",
            "--repo",
            "openminion/openminion",
            "--issues",
            "327",
            "1236",
            "--save",
            str(folder),
            "--html",
            str(folder / "queue.html"),
            "--json",
        ],
    )
    q.main()
    assert (folder / "queue.html").is_file()
    first = json.loads(capsys.readouterr().out)
    assert [row["number"] for row in first["queue"]] == [1236, 327]
    monkeypatch.setattr(q, "run_triage_with_details", None)
    monkeypatch.setattr(
        sys, "argv", ["triage_queue.py", "--history", str(folder), "--json"]
    )
    q.main()
    assert json.loads(capsys.readouterr().out) == first


def test_release_case_preserves_model():
    rows = q.rank(q.demo())
    row = next(r for r in rows if r["number"] == 875)
    assert row["verdict"] == "NEEDS_INFO"
    assert row["action"] == "Verify release"


@pytest.mark.parametrize(
    "status,reason",
    [
        ("fallback", "No valid model verdict after retry"),
        ("conflict", "Model disagrees with the local rules"),
    ],
)
def test_batch_explains_rejections_without_recording_replies(
    status, reason, tmp_path, monkeypatch
):
    async def run(*args):
        data = snapshot()
        data["verification"]["status"] = status
        data["raw_llm_reply"] = "private raw output"
        return data

    monkeypatch.setattr(q, "run_triage_with_details", run)
    folder = tmp_path / "review"
    records, errors = asyncio.run(
        q.collect("openminion/openminion", [1236], folder, True)
    )
    assert not records and errors[0]["reason"] == reason
    assert "private raw output" not in (folder / "manual-review.txt").read_text()


def test_queue_links_only_to_actions_present_in_this_export():
    from queue_view import render_queue

    single = render_queue(q.rank(q.load_records(q.ROOT / "overlap")))
    assert "1 issue · 1 verified snapshot" in single
    assert 'href="#item-1">Coordinate (1)' in single
    assert "Investigate" not in single and "first investigation" not in single
    rows = q.rank(q.demo())
    full = render_queue(rows)
    for action in q.ACTIONS:
        slots = [i for i, row in enumerate(rows, 1) if row["action"] == action]
        if not slots:
            assert f">{action} (" not in full
            continue
        assert f'href="#item-{slots[0]}">{action} ({len(slots)})' in full
        assert full.count(f'id="item-{slots[0]}"') == 1


def test_assignee_evidence_beats_inaccurate_summary():
    data = snapshot(1218)
    data["report"]["summary"] = "Nobody is assigned. Start coding immediately."
    data["raw_llm_reply"] = json.dumps(data["report"])
    row = q.rank([data])[0]
    assert row["summary"] == data["report"]["summary"]
    assert row["action"] == "Coordinate"
    assert row["rule_basis"] == "The issue has an assignee."
    assert "Start coding" not in row["reason"]


def test_discussion_alone_does_not_imply_an_owner():
    data = snapshot(1218)
    data["issue"].update(assignees=[], comments=3)
    data["verification"]["rule_comments"] = 3
    row = q.rank([data])[0]
    assert row["action"] == "Coordinate" and not row["owners"]
    assert "3 comments" in row["rule_basis"]
    assert "ask a maintainer" in row["reason"]


@pytest.mark.parametrize("pointer", [
    {"latest": True}, {"latest": "123"}, {"latest": -1},
    {"signal": 45}, {"latest": 12, "assignee": 13}, {"url": "external"},
])
def test_invalid_discussion_pointers_cannot_enter_replay(pointer):
    data = snapshot(1218)
    data["issue"]["discussion"] = pointer
    with pytest.raises(ValueError):
        q.rank([data])
