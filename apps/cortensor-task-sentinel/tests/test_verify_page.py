"""docs/verify.js must decide exactly what receipts.py decides.

Node runs the browser code on the same inputs, and every result is compared with the Python code:
signed bytes, signature verdicts, quorum rows and the dropped count.
"""

import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from cortensor_validator import receipts

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(
    NODE is None, reason="node is not installed, so the browser verifier is not checked"
)


def _make_runner(folder: Path, source: str):
    # A copy in a fresh folder, so no package.json above the repository can change how Node loads it.
    folder.mkdir()
    (folder / "verify.js").write_text(source, encoding="utf-8")
    shutil.copy(ROOT / "tests" / "verify_harness.cjs", folder)

    def run(request: dict) -> dict:
        out = subprocess.run(
            [NODE, str(folder / "verify_harness.cjs")],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout)

    return run


@pytest.fixture
def run_js(tmp_path):
    return _make_runner(tmp_path / "js", (ROOT / "docs" / "verify.js").read_text(encoding="utf-8"))


def _key():
    private = Ed25519PrivateKey.generate()
    return private, receipts.public_hex(private)


def _signed(private, pub, **fields) -> dict:
    receipt = {
        "task_id": "task-1",
        "validator_id": "val",
        "epoch": 7,
        "outcome": "CERTIFIED",
        "code_hash": "ab" * 32,
        "timestamp_ns": 1765400000123456789,
        "public_key": pub,
    }
    receipt.update(fields)
    receipt["signature"] = receipts.sign_receipt(receipt, private)
    return receipt


def _lines(rows) -> str:
    return "".join(json.dumps(r) + "\n" for r in rows)


def _python_tally(tmp_path, files: list[dict], trusted_text: str, minimum: int) -> dict:
    paths = []
    for i, file in enumerate(files):
        path = tmp_path / f"py{i}.jsonl"
        path.write_text(file["text"], encoding="utf-8")
        paths.append(path)
    trusted_path = tmp_path / "trusted.txt"
    trusted_path.write_text(trusted_text, encoding="utf-8")
    trusted = receipts.load_trusted(trusted_path)
    rows, dropped = receipts.tally_with_dropped(paths, minimum, trusted)
    valid = [
        receipts.receipt_valid(r, trusted)
        for p in paths
        for r in receipts.read_receipts(p)
    ]
    keys = ("task_id", "code_hash", "decision", "yes", "no")
    return {
        "rows": [dict(zip(keys, row)) for row in rows],
        "dropped": dropped,
        "valid": valid,
    }


def _js_and_python_tally(run_js, tmp_path, files, trusted_text, minimum) -> tuple[dict, dict]:
    expected = _python_tally(tmp_path, files, trusted_text, minimum)
    return run_js({"op": "tally", "files": files, "trusted": trusted_text, "minimum": minimum}), expected


def _assert_same_tally(run_js, tmp_path, files, trusted_text, minimum) -> dict:
    got, expected = _js_and_python_tally(run_js, tmp_path, files, trusted_text, minimum)
    assert got == expected
    return got


def _nested(levels: int) -> list:
    """`levels` lists inside each other. As a receipt field it puts the receipt at depth levels + 1."""
    value: list = []
    for _ in range(levels - 1):
        value = [value]
    return value


def _named_cases():
    (a, pa), (b, pb), (c, pc), (m, pm) = _key(), _key(), _key(), _key()
    trusted = f"{pa}\n{pb}  # comment\n{pc.upper()}\n"
    clean = [
        _signed(k, p, validator_id=n)
        for k, p, n in ((a, pa, "a"), (b, pb, "b"), (c, pc, "c"))
    ]
    forged_line = json.dumps(clean[0])
    at = forged_line.index('"code_hash": "') + len('"code_hash": "')
    forged_line = (
        forged_line[:at]
        + ("0" if forged_line[at] != "0" else "1")
        + forged_line[at + 1 :]
    )
    unicode_id = "tâche π \U0001f600 ￿"
    return trusted, {
        "clean": [{"name": "a", "text": _lines(clean)}],
        "forged byte": [{"name": "a", "text": forged_line + "\n" + _lines(clean[1:])}],
        "untrusted key": [
            {
                "name": "a",
                "text": _lines(clean + [_signed(m, pm, outcome="REJECTED")] * 3),
            }
        ],
        "equivocation": [
            {"name": "a", "text": _lines(clean + [_signed(a, pa, outcome="REJECTED")])}
        ],
        "duplicate file": [
            {"name": "a", "text": _lines(clean[:2])},
            {"name": "b", "text": _lines(clean[:2])},
        ],
        "non ascii task id": [
            {
                "name": "a",
                "text": "".join(
                    json.dumps(_signed(k, p, task_id=unicode_id), ensure_ascii=False)
                    + "\n"
                    for k, p in ((a, pa), (b, pb), (c, pc))
                ),
            }
        ],
        "big timestamp": [
            {
                "name": "a",
                "text": _lines(
                    [
                        _signed(k, p, timestamp_ns=2**64 + 1)
                        for k, p in ((a, pa), (b, pb), (c, pc))
                    ]
                ),
            }
        ],
        "number task ids": [
            {"name": "a", "text": _lines([_signed(a, pa, task_id=1), _signed(b, pb, task_id=1.0), _signed(c, pc, task_id=True)])}
        ],
        "deep nesting": [{"name": "a", "text": "[" * 100000 + "]" * 100000 + "\n" + "{" * 50000 + "\n" + _lines(clean)}],
        "nesting at depth 64, 65 and 3000": [
            {
                "name": "a",
                "text": _lines([_signed(k, p, extra=_nested(63)) for k, p in ((a, pa), (b, pb))])
                + _lines([_signed(c, pc, extra=_nested(64))])
                + _lines([_signed(k, p, extra=_nested(2999)) for k, p in ((a, pa), (b, pb), (c, pc))]),
            }
        ],
        "missing field": [
            {
                "name": "a",
                "text": _lines(
                    [{k: v for k, v in r.items() if k != "epoch"} for r in clean]
                ),
            }
        ],
        "unknown outcome, junk lines and line separators": [
            {
                "name": "a",
                "text": json.dumps(_signed(a, pa, outcome="MAYBE"))
                + "\n\n  \t\nnot json "
                + json.dumps(clean[1])
                + "\r\n[1, 2]\x0c"
                + json.dumps(clean[2])
                + "\x1c{}\n",
            }
        ],
        "one key in upper and lower case": [{"name": "a", "text": _lines(clean[:2] + [_signed(a, pa.upper(), validator_id="a2")])}],
        "uppercase key and spaced hex": [
            {
                "name": "a",
                "text": _lines(
                    [
                        dict(clean[0], public_key=pa.upper()),
                        dict(clean[1], signature=" " + clean[1]["signature"] + " "),
                    ]
                ),
            }
        ],
    }


@pytest.mark.parametrize("minimum", [1, 2, 3])
def test_browser_tally_matches_python_on_named_cases(run_js, tmp_path, minimum) -> None:
    trusted, cases = _named_cases()
    seen = set()
    for name, files in cases.items():
        got = _assert_same_tally(run_js, tmp_path, files, trusted, minimum)
        seen.update(row["decision"] for row in got["rows"])
        if name == "forged byte":
            assert got["valid"][0] is False
        if name == "equivocation":
            assert got["rows"][0]["yes"] == 2
        if name == "one key in upper and lower case":
            assert got["rows"][0]["yes"] == 2
        if name == "nesting at depth 64, 65 and 3000":
            assert got["valid"] == [True, True, False, False, False, False]
    if minimum == 3:
        assert seen == {"ACCEPT", "NO_QUORUM"}


def _rand_str(rng: random.Random, surrogates: bool) -> str:
    pools = [
        [chr(i) for i in range(0x20, 0x7F)],
        [chr(i) for i in range(0x20)] + ["\x7f", '"', "\\", "/"],
        ["é", "ÿ", "π", "中", " ", " ", "﻿", "￿", ""],
        ["\U0001f600", "\U00010000", "\U0010ffff", "\U0001d11e"],
    ]
    if surrogates:
        pools.append(["\ud800", "\udbff", "\udc00", "\udfff"])
    return "".join(rng.choice(rng.choice(pools)) for _ in range(rng.randint(0, 12)))


def _rand_number(rng: random.Random):
    pick = rng.randint(0, 5)
    if pick == 0:
        return rng.randint(-(2**80), 2**80)
    if pick == 1:
        return rng.choice([0, -1, 2**53 + 1, 2**63 - 1, 10**30])
    if pick == 2:
        return rng.choice(
            [
                0.0,
                -0.0,
                0.1,
                1e16,
                1e15,
                1e-5,
                1e-4,
                1.5e-7,
                123456789.125,
                2.0**60,
                -1e300,
            ]
        )
    if pick == 3:
        return rng.uniform(-1e6, 1e6)
    return rng.random() * 10 ** rng.randint(-30, 30) * rng.choice([1, -1])


def _rand_value(rng: random.Random, surrogates: bool, depth: int = 0):
    pick = rng.randint(0, 6 if depth < 3 else 3)
    if pick == 0:
        return _rand_str(rng, surrogates)
    if pick == 1:
        return _rand_number(rng)
    if pick == 2:
        return rng.choice([True, False, None])
    if pick == 3:
        return _rand_str(rng, surrogates)
    if pick == 4:
        return [
            _rand_value(rng, surrogates, depth + 1) for _ in range(rng.randint(0, 4))
        ]
    return {
        _rand_str(rng, surrogates): _rand_value(rng, surrogates, depth + 1)
        for _ in range(rng.randint(0, 4))
    }


def _fuzz_lines() -> tuple[list[str], str, set[str]]:
    rng = random.Random(20261210)
    signers = [_key() for _ in range(4)]
    trusted = "".join(pub + "\n" for _, pub in signers[:3])
    trusted_set = {pub for _, pub in signers[:3]}
    lines = []
    for _ in range(500):
        surrogates = rng.random() < 0.3
        private, pub = rng.choice(signers)
        fields = {
            "task_id": _rand_str(rng, surrogates)
            if rng.random() < 0.7
            else _rand_value(rng, surrogates),
            "validator_id": _rand_value(rng, surrogates),
            "epoch": _rand_number(rng),
            "outcome": rng.choice(
                [
                    "CERTIFIED",
                    "REJECTED",
                    "CERTIFIED",
                    "REJECTED",
                    "certified",
                    _rand_str(rng, surrogates),
                ]
            ),
            "code_hash": _rand_str(rng, surrogates) if rng.random() < 0.85 else _rand_value(rng, surrogates),
            "timestamp_ns": rng.randint(0, 2**64),
            "public_key": pub.upper() if rng.random() < 0.1 else pub,
            "extra": _rand_value(rng, surrogates),
        }
        receipt = _signed(private, pub, **fields)
        if rng.random() < 0.2:
            field = rng.choice(receipts.FIELDS)
            receipt[field] = _rand_value(rng, surrogates)
        if rng.random() < 0.05:
            del receipt[rng.choice(receipts.FIELDS)]
        lines.append(json.dumps(receipt, ensure_ascii=surrogates or rng.random() < 0.5))
    return lines, trusted, trusted_set


def _python_lines(lines: list[str], trusted_set: set[str]) -> list[dict]:
    expected = []
    for line in lines:
        value = json.loads(line)
        whole = isinstance(value, dict) and all(k in value for k in receipts.FIELDS)
        signed = receipts._message(value).decode("ascii") if whole else None
        expected.append(
            {"signed": signed, "valid": receipts.receipt_valid(value, trusted_set)}
        )
    return expected


def test_browser_signed_bytes_and_verdicts_match_python_on_500_random_receipts(run_js) -> None:
    lines, trusted, trusted_set = _fuzz_lines()
    got = run_js({"op": "lines", "lines": lines, "trusted": trusted})
    assert set(got["trusted"]) == trusted_set
    expected = _python_lines(lines, trusted_set)
    mismatches = [
        (line, e, g) for line, e, g in zip(lines, expected, got["lines"]) if e != g
    ]
    assert not mismatches, mismatches[:3]
    # The sample is not degenerate: both verdicts and many signed texts occur.
    assert 100 < sum(e["valid"] for e in expected) < 400
    assert sum(e["signed"] is not None for e in expected) > 400


def test_browser_reads_number_spellings_the_way_python_does(run_js) -> None:
    lines = [
        '{"task_id":"t","validator_id":"v","epoch":1.50E+1,"outcome":"CERTIFIED","code_hash":"h","timestamp_ns":-0,"public_key":"k"}',
        '{"task_id":"t","validator_id":"v","epoch":1e2,"outcome":"CERTIFIED","code_hash":"h","timestamp_ns":12345678901234567890123,"public_key":"k"}',
        '{"task_id":"t","validator_id":"v","epoch":-0.0,"outcome":"CERTIFIED","code_hash":"h","timestamp_ns":0.000012,"public_key":"k"}',
        '{"task_id":"t","validator_id":"v","epoch":'
        + "9" * 4301
        + ',"outcome":"CERTIFIED","code_hash":"h","timestamp_ns":1,"public_key":"k"}',
    ]
    got = run_js({"op": "lines", "lines": lines, "trusted": ""})["lines"]
    for line, result in zip(lines, got):
        try:
            value = json.loads(line)
        except ValueError:
            assert result["signed"] is None
            continue
        assert result["signed"] == receipts._message(value).decode("ascii")


@pytest.mark.parametrize(
    "stub, message",
    [
        ("no-source", "cannot verify exact integers"),
        ("no-ed25519", "cannot verify Ed25519 signatures"),
    ],
)
def test_browser_refuses_to_decide_without_exact_integers_or_ed25519(
    run_js, stub, message
) -> None:
    trusted, cases = _named_cases()
    got = run_js(
        {
            "op": "tally",
            "files": cases["clean"],
            "trusted": trusted,
            "minimum": 1,
            "stub": stub,
        }
    )
    assert got["unsupported"] is True
    assert message in got["error"]
    assert "rows" not in got


def _embedded_sample() -> dict:
    page = (ROOT / "docs" / "verify.html").read_text(encoding="utf-8")
    block = re.search(
        r'<script type="application/json" id="sample">(.*?)</script>', page, re.DOTALL
    )
    return json.loads(block.group(1))


def test_page_sample_is_the_committed_receipts_and_matches_sentinel_quorum(
    run_js, tmp_path
) -> None:
    sample = _embedded_sample()
    folder = ROOT / "examples" / "receipts"
    assert sample["trusted"] == (folder / "trusted.txt").read_text(encoding="utf-8")
    assert sorted(sample["files"]) == sorted(p.name for p in folder.glob("*.jsonl"))
    for name, text in sample["files"].items():
        assert text == (folder / name).read_text(encoding="utf-8")
    files = [{"name": name, "text": text} for name, text in sample["files"].items()]
    got = _assert_same_tally(
        run_js, tmp_path, files, sample["trusted"], sample["minimum"]
    )
    assert {r["task_id"]: r["decision"] for r in got["rows"]}[
        "task-honest-fibonacci"
    ] == "ACCEPT"
    assert got["dropped"] == 4
    # The page's forge button changes one character of the code hash in the first certified receipt.
    first = files[0]["text"].split("\n")
    i = next(n for n, line in enumerate(first) if '"outcome": "CERTIFIED"' in line)
    at = first[i].index('"code_hash": "') + len('"code_hash": "')
    first[i] = (
        first[i][:at] + ("1" if first[i][at] == "0" else "0") + first[i][at + 1 :]
    )
    forged = [{"name": files[0]["name"], "text": "\n".join(first)}] + files[1:]
    got = _assert_same_tally(
        run_js, tmp_path, forged, sample["trusted"], sample["minimum"]
    )
    assert {r["task_id"]: r["decision"] for r in got["rows"]}[
        "task-honest-fibonacci"
    ] == "NO_QUORUM"
    assert got["dropped"] == 5


# Each pair is a line of docs/verify.js and a plausible wrong version of it.
PLANTED_BUGS = {
    "keys sorted by UTF-16 unit": ("const keys = Object.keys(v).sort(byCodePoint);", "const keys = Object.keys(v).sort();"),
    "DEL left unescaped": ("c > 0x7e", "c > 0x7f"),
    "float exponent from 1e16": ("decpt <= 16", "decpt <= 15"),
    "equivocation not dropped": (
        "const both = new Set([...g.CERTIFIED].filter((k) => g.REJECTED.has(k)));",
        "const both = new Set();",
    ),
    "big integers rounded": ("return new PyNum(BigInt(src).toString());", "return new PyNum(String(value));"),
    "string ids not required": ('if (typeof r.task_id !== "string" || typeof r.code_hash !== "string") return false;', ""),
    "depth limit off by one": ("if (depth > MAX_DEPTH) return false;", "if (depth > MAX_DEPTH + 1) return false;"),
    "key case kept in votes": (
        "votes.get(key)[r.outcome].add(r.public_key.toLowerCase());",
        "votes.get(key)[r.outcome].add(r.public_key);",
    ),
}


def _disagrees(run_js, tmp_path) -> bool:
    trusted, cases = _named_cases()
    for minimum in (1, 2, 3):
        for files in cases.values():
            got, expected = _js_and_python_tally(run_js, tmp_path, files, trusted, minimum)
            if got != expected:
                return True
    lines, trusted, trusted_set = _fuzz_lines()
    return run_js({"op": "lines", "lines": lines, "trusted": trusted})["lines"] != _python_lines(lines, trusted_set)


@pytest.mark.parametrize("bug", sorted(PLANTED_BUGS))
def test_each_planted_bug_in_the_browser_code_is_caught(tmp_path, bug) -> None:
    good, bad = PLANTED_BUGS[bug]
    source = (ROOT / "docs" / "verify.js").read_text(encoding="utf-8")
    assert source.count(good) == 1
    assert _disagrees(_make_runner(tmp_path / "js", source.replace(good, bad)), tmp_path)
