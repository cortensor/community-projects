import json

import pytest

from hallmarked.canon import canonical_json, sha256_file, sha256_hex
from hallmarked.ledger import GENESIS, Ledger, check_chain, read_ledger


def test_canonical_json_is_order_independent():
    assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1}) == b'{"a":2,"b":1}'


def test_chain_links_and_is_clean(tmp_path):
    led = Ledger(tmp_path / "ledger.jsonl")
    r0 = led.append("job_opened", data={"id": "j1"})
    r1 = led.append("review_sealed", path="reviews/w1.attempt1.json", sha256="ab" * 32)
    assert r0["seq"] == 0 and r0["prev"] == GENESIS
    assert r1["prev"] == r0["hash"] and led.head == r1["hash"]
    assert check_chain(read_ledger(tmp_path / "ledger.jsonl")) == []


def test_reopen_continues_chain(tmp_path):
    p = tmp_path / "ledger.jsonl"
    first = Ledger(p).append("a")
    second = Ledger(p).append("b")
    assert second["seq"] == 1 and second["prev"] == first["hash"]


def test_edited_record_is_reported(tmp_path):
    p = tmp_path / "ledger.jsonl"; led = Ledger(p); led.append("a"); led.append("b"); led.append("c")
    lines = p.read_text().splitlines()
    rec = json.loads(lines[1]); rec["kind"] = "x"; lines[1] = json.dumps(rec)
    p.write_text("\n".join(lines) + "\n")
    assert [pr.seq for pr in check_chain(read_ledger(p))][0] == 1


def test_deleted_record_is_reported(tmp_path):
    p = tmp_path / "ledger.jsonl"; led = Ledger(p); led.append("a"); led.append("b"); led.append("c")
    lines = p.read_text().splitlines(); del lines[1]
    p.write_text("\n".join(lines) + "\n")
    assert check_chain(read_ledger(p)) != []


def test_blank_trailing_lines_are_ignored(tmp_path):
    p = tmp_path / "ledger.jsonl"; Ledger(p).append("a")
    p.write_text(p.read_text() + "\n\n  \n")
    assert len(read_ledger(p)) == 1


def test_invalid_json_line_raises_valueerror_with_line_number(tmp_path):
    p = tmp_path / "ledger.jsonl"; led = Ledger(p); led.append("a")
    p.write_text(p.read_text() + "{not json\n")
    with pytest.raises(ValueError, match="line 2"):
        read_ledger(p)


def test_malformed_records_do_not_crash_check_chain():
    probs = check_chain([{"kind": "a"}, "junk", {"seq": "x", "prev": 1, "hash": None}])
    assert [p.seq for p in probs] and all(isinstance(p.seq, int) for p in probs)


def test_sha256_helpers(tmp_path):
    f = tmp_path / "f.bin"; f.write_bytes(b"abc")
    assert sha256_file(f) == sha256_hex(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
