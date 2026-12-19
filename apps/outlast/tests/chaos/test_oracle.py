"""The oracle: what happened to each business key, judged only from the ledger and from what
each submitter ended up believing."""

from __future__ import annotations

from outlast.chaos.oracle import CLASSES, Oracle, summarize

A, B, X = "hash-a", "hash-b", "hash-nobody-sent"


def judge(rows, beliefs, submitted=((("k", A)),)):
    oracle = Oracle()
    for key, sha in submitted:
        oracle.submitted(key, sha)
    return oracle.classify(rows, beliefs)["k"]


def test_completed_is_one_row_and_the_submitter_knows():
    assert judge([("k", A)], {("k", A): "done"}) == "completed"


def test_duplicated_is_more_than_one_row_whatever_anyone_believes():
    assert judge([("k", A), ("k", A)], {("k", A): "done"}) == "duplicated"


def test_wrong_is_a_submitter_told_done_for_input_that_was_not_recorded():
    both = (("k", A), ("k", B))
    assert judge([("k", A)], {("k", A): "done", ("k", B): "done"}, both) == "wrong"
    assert judge([("k", A)], {("k", A): "done", ("k", B): "conflict"}, both) == "completed"
    # whichever arrived first wins; the other must be told so
    assert judge([("k", B)], {("k", A): "conflict", ("k", B): "done"}, both) == "completed"


def test_wrong_is_also_a_row_nobody_submitted():
    assert judge([("k", X)], {("k", A): "done"}) == "wrong"


def test_lost_is_no_row_while_a_submitter_believes_it_is_done():
    assert judge([], {("k", A): "done"}) == "lost"


def test_failed_is_no_row_and_the_submitter_was_told_it_failed():
    assert judge([], {("k", A): "gave_up"}) == "failed"


def test_stuck_is_no_row_and_someone_still_trying_at_the_end():
    assert judge([], {("k", A): "trying"}) == "stuck"
    assert judge([], {}) == "stuck"  # submitted, and the submitter has no answer at all


def test_unacknowledged_is_a_row_the_submitter_does_not_know_about():
    assert judge([("k", A)], {("k", A): "gave_up"}) == "unacknowledged"
    assert judge([("k", A)], {("k", A): "trying"}) == "unacknowledged"


def test_precedence_duplicated_then_wrong_then_the_rest():
    both = (("k", A), ("k", B))
    assert judge([("k", A), ("k", B)], {("k", A): "done", ("k", B): "done"}, both) == "duplicated"
    assert judge([("k", A)], {("k", A): "trying", ("k", B): "done"}, both) == "wrong"


def test_every_submitted_key_is_classified_and_rows_for_unknown_keys_are_wrong():
    oracle = Oracle()
    oracle.submitted("k1", A)
    oracle.submitted("k2", A)
    result = oracle.classify([("k1", A), ("ghost", A)], {("k1", A): "done", ("k2", A): "gave_up"})
    assert result == {"k1": "completed", "k2": "failed", "ghost": "wrong"}
    counts = summarize(result)
    assert set(counts) == set(CLASSES)
    assert (counts["completed"], counts["failed"], counts["wrong"], counts["lost"]) == (1, 1, 1, 0)


def test_an_input_two_submitters_sent_is_done_only_when_both_were_told():
    from outlast.chaos.oracle import merge_beliefs

    rows = [("a", "k", A, "done"), ("b", "k", A, "trying"), ("b", "k2", B, "conflict"), ("a", "k2", A, "done")]
    assert merge_beliefs(rows) == {("k", A): "trying", ("k2", B): "conflict", ("k2", A): "done"}
    assert merge_beliefs([("a", "k", A, "done"), ("b", "k", A, "done")]) == {("k", A): "done"}
    assert merge_beliefs([("a", "k", A, "gave_up"), ("b", "k", A, "done")]) == {("k", A): "gave_up"}
