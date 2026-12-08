"""Offline unit tests for MinionTest's deterministic parts (no model calls).

Run: uv run pytest unit_tests -q
"""

import ast
from pathlib import Path

import pytest

from miniontest import pipeline as p
from miniontest.tools import (
    MAX_TOOL_RESULT_CHARS,
    changes_documented_example,
    documented_raise_missing,
    extract_call_deps,
    extract_examples,
    extract_spec_entries,
    function_source,
    replace_function,
    unresolved_imports,
)

PRICING = Path("examples/pricing.py").read_text(encoding="utf-8")

PYTEST_OUTPUT = """exit_code=1
..F.F
================================== FAILURES ===================================
__________________________ test_shipping_cost_free ___________________________
tests\\test_pricing.py:20: in test_shipping_cost_free
    assert shipping_cost(100.0) == 0.0
E   assert 9.9 == 0.0
_________________________ TestTotal.test_boundary[100.0] _______________________
tests\\test_pricing.py:30: in test_boundary
    assert order_total([(100.0, 1)]) == 100.0
E   assert 109.9 == 100.0
=========================== short test summary info ===========================
FAILED tests/test_pricing.py::test_shipping_cost_free - assert 9.9 == 0.0
FAILED tests/test_pricing.py::TestTotal::test_boundary[100.0] - assert 109.9 == 100.0
2 failed, 3 passed in 0.10s
"""

TEST_FILE = """import pytest


def test_a():
    assert 1 == 2


class TestTotal:
    @pytest.mark.parametrize("x", [1])
    def test_boundary(self, x):
        assert x == 0
"""


@pytest.mark.parametrize(
    "instructions",
    [
        p.WRITE_INSTRUCTIONS,
        p.TRIAGE_INSTRUCTIONS,
        p.VERIFY_INSTRUCTIONS,
        p.FIX_INSTRUCTIONS,
    ],
)
def test_instructions_fit_sdk_identity_budget(instructions: str) -> None:
    # openminion 0.1.25 cuts Agent instructions at ~150 tokens in some phases (finding F11)
    assert len(instructions) <= p.MAX_INSTRUCTION_CHARS


def test_spec_has_docstrings_but_no_implementation() -> None:
    spec = extract_spec_entries(PRICING)
    assert set(spec) == {"apply_discount", "shipping_cost", "order_total"}
    assert "100.00 or more" in spec["shipping_cost"]
    assert "return" not in spec["shipping_cost"]


def test_parse_failure_blocks_and_counts() -> None:
    blocks = p.parse_failure_blocks(PYTEST_OUTPUT)
    assert set(blocks) == {"test_shipping_cost_free", "test_boundary"}
    assert "9.9 == 0.0" in blocks["test_shipping_cost_free"]
    assert p.parse_counts(PYTEST_OUTPUT) == (3, 2)


def test_test_key_normalizes_names() -> None:
    assert p.test_key("tests/t.py::TestA::test_b[1-2] - msg") == "test_b"
    assert p.test_key("TestTotal.test_boundary") == "test_boundary"


def test_verdicts_from_text() -> None:
    p.VERDICTS.clear()
    p.verdicts_from_text(
        'ok {"verdicts": [{"test": "test_a", "verdict": "source_bug", "reason": "r"}]}'
    )
    assert p.VERDICTS == [{"test": "test_a", "verdict": "source_bug", "reason": "r"}]


def test_get_failure_fits_tool_result_limit(tmp_path: Path) -> None:
    test_file = tmp_path / "test_pricing.py"
    test_file.write_text(
        "def test_shipping_cost_free():\n    assert shipping_cost(100.0) == 0.0\n" * 1,
        encoding="utf-8",
    )
    p.STATE["test_path"] = test_file
    p.STATE["spec_entries"] = extract_spec_entries(PRICING)
    p.FAILURES.clear()
    p.FAILURES["test_shipping_cost_free"] = "E   assert 9.9 == 0.0\n" * 100
    out = p.get_failure("tests/test_pricing.py::test_shipping_cost_free")
    assert len(out) <= MAX_TOOL_RESULT_CHARS
    assert "100.00 or more" in out  # only the docstring of the function the test uses
    assert "apply_discount" not in out


def test_replace_function_keeps_rest_and_indentation(tmp_path: Path) -> None:
    f = tmp_path / "test_x.py"
    f.write_text(TEST_FILE, encoding="utf-8")
    result = replace_function(
        f, "test_boundary", "def test_boundary(self, x):\n    assert x == 1\n"
    )
    assert result == "replaced test_boundary"
    text = f.read_text(encoding="utf-8")
    assert "def test_a():" in text
    assert "        assert x == 1" in text
    assert (
        "@pytest.mark.parametrize" not in text
    )  # decorators are part of the replaced def
    assert function_source(f, "test_boundary") is not None


def test_replace_function_rejects_invalid_python(tmp_path: Path) -> None:
    f = tmp_path / "test_x.py"
    f.write_text(TEST_FILE, encoding="utf-8")
    assert replace_function(f, "test_a", "def test_a(:\n  pass").startswith("error")
    assert f.read_text(encoding="utf-8") == TEST_FILE


def test_spec_includes_helpers_the_code_calls() -> None:
    entries = extract_spec_entries(PRICING)
    deps = extract_call_deps(PRICING)
    assert deps["order_total"] == {"apply_discount", "shipping_cost"}
    names = p.spec_names_for("assert order_total([(10.0, 1)]) == 19.9", entries, deps)
    assert names[0] == "order_total"
    assert set(names) == {"order_total", "apply_discount", "shipping_cost"}


def test_parse_collection_errors() -> None:
    out = (
        "ERROR collecting test_x.py\n"
        "In test_x.py::test_apply_discount_invalid: function uses no argument 'price'\n"
        "!!! Interrupted: 1 error during collection !!!\n1 error in 0.18s"
    )
    broken = p.parse_collection_errors(out)
    assert list(broken) == ["test_apply_discount_invalid"]
    assert "no argument 'price'" in broken["test_apply_discount_invalid"]
    assert p.parse_collection_errors(PYTEST_OUTPUT) == {}


INVENTORY = Path("examples/inventory.py").read_text(encoding="utf-8")


def test_extract_docstring_examples() -> None:
    assert ("normalize_sku", " ab 12 ", "AB-12") in extract_examples(INVENTORY)
    assert extract_examples(PRICING) == []


def test_guard_rejects_changing_a_documented_example() -> None:
    examples = extract_examples(INVENTORY)
    old = "def test_basic():\n    assert normalize_sku(' ab 12 ') == 'AB-12'\n"
    bent = 'def test_basic():\n    assert normalize_sku(" ab 12 ") == "-AB-12-"\n'
    other = "def test_basic():\n    assert normalize_sku('ab') == 'AB'\n"
    assert changes_documented_example(old, bent, examples) == (
        "normalize_sku",
        " ab 12 ",
        "AB-12",
    )
    assert changes_documented_example(old, old, examples) is None
    # replacing an unrelated assertion is allowed only if the example is kept elsewhere
    assert changes_documented_example(other, bent, examples) is None


def test_verdict_must_quote_the_real_docstring() -> None:
    p.STATE["spec_entries"] = extract_spec_entries(PRICING)
    invented = {"verdict": "test_bug", "quote": "Free shipping for orders over 100.00"}
    real = {
        "verdict": "source_bug",
        "quote": "free shipping for orders of 100.00 or more.",
    }
    assert not p.is_grounded(invented)
    assert not p.is_grounded({"verdict": "test_bug"})
    assert p.is_grounded(real)
    assert p.is_grounded({"verdict": "spec_gap"})


def test_settle_prefers_grounded_verdict_else_needs_review() -> None:
    p.STATE["spec_entries"] = extract_spec_entries(PRICING)
    real = {
        "verdict": "source_bug",
        "quote": "Free shipping for orders of 100.00 or more",
    }
    invented = {"verdict": "test_bug", "quote": "orders over 100.00 ship free"}
    assert p.settle(real, invented)["verdict"] == "source_bug"
    assert p.settle(invented, real)["verdict"] == "source_bug"
    assert p.settle(invented, invented)["verdict"] == "needs_review"


def _bench_ground_truth() -> dict[str, str]:
    """GROUND_TRUTH from scripts/bench.py, read without importing it (no SDK start-up)."""
    tree = ast.parse(Path("scripts/bench.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "GROUND_TRUTH" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError("GROUND_TRUTH not found in scripts/bench.py")


def _function_bodies(source: str) -> dict[str, str]:
    """{name: ast dump of the body without its docstring} for top-level functions."""
    bodies: dict[str, str] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef):
            body = node.body[1:] if ast.get_docstring(node) else node.body
            bodies[node.name] = "".join(ast.dump(stmt) for stmt in body)
    return bodies


@pytest.mark.parametrize("module, seeded", sorted(_bench_ground_truth().items()))
def test_benchmark_oracle_differs_only_in_the_seeded_function(
    module: str, seeded: str
) -> None:
    """The oracle scoring is only fair if each example has exactly one seeded defect, in the
    function named in GROUND_TRUTH, and the docstrings (the spec) are identical in both copies."""
    example = Path(module).read_text(encoding="utf-8")
    oracle = (Path("bench/oracle") / module).read_text(encoding="utf-8")
    assert extract_spec_entries(example) == extract_spec_entries(oracle)
    ex_bodies, or_bodies = _function_bodies(example), _function_bodies(oracle)
    assert ex_bodies.keys() == or_bodies.keys()
    differing = {name for name in ex_bodies if ex_bodies[name] != or_bodies[name]}
    assert differing == {seeded}


def test_billing_seeded_bug_hides_from_sum_checks() -> None:
    """The billing defect keeps every property a code-reading test would check (exact sum,
    shares within one cent); only the spec's 'extra cents go to the first shares' exposes it."""
    from bench.oracle.examples import billing as fixed
    from examples import billing as buggy

    for total, people in [(1000, 3), (1001, 4), (7, 7), (5, 9), (0, 2)]:
        for impl in (buggy, fixed):
            shares = impl.split_bill(total, people)
            assert sum(shares) == total
            assert max(shares) - min(shares) <= 1
    assert fixed.split_bill(1000, 3) == [334, 333, 333]
    assert buggy.split_bill(1000, 3) == [333, 333, 334]


def test_grades_seeded_bug_turns_invalid_input_into_plausible_data() -> None:
    """The grades defect agrees with every documented example; only the spec's error contract
    ('Raises ValueError ... outside 0..100') exposes that out-of-range input is silently clamped."""
    from bench.oracle.examples import grades as fixed
    from examples import grades as buggy

    for impl in (buggy, fixed):
        assert impl.parse_percent("45%") == 45.0
        assert impl.parse_percent(" 12.5 % ") == 12.5
        with pytest.raises(ValueError):
            impl.parse_percent("45")
    assert buggy.parse_percent("150%") == 100.0
    assert buggy.parse_percent("-5%") == 0.0
    for bad in ("150%", "-5%"):
        with pytest.raises(ValueError):
            fixed.parse_percent(bad)
    assert ("parse_percent", "45%", 45.0) in extract_examples(
        Path("examples/grades.py").read_text(encoding="utf-8")
    )


def test_documented_exception_not_raised_is_decided_by_code() -> None:
    """Run on grades: both agents called this a test bug although pytest said DID NOT RAISE
    and the docstring says 'Raises ValueError ... outside 0..100'. Code now decides."""
    spec = extract_spec_entries(Path("examples/grades.py").read_text(encoding="utf-8"))
    test_src = "def test_high():\n    with pytest.raises(ValueError):\n        parse_percent('101%')\n"
    failure = (
        "    with pytest.raises(ValueError):\nE   Failed: DID NOT RAISE ValueError"
    )
    function, exception, sentence = documented_raise_missing(test_src, failure, spec)
    assert (function, exception) == ("parse_percent", "ValueError")
    assert "outside 0..100" in sentence
    assert sentence.lower() in " ".join(spec["parse_percent"].split()).lower()
    # older pytest wording
    old = "E   Failed: DID NOT RAISE <class 'ValueError'>"
    assert documented_raise_missing(test_src, old, spec) is not None


@pytest.mark.parametrize(
    "test_src, failure",
    [
        # an ordinary assertion failure is left to the agents
        (
            "def test_a():\n    assert parse_percent('45%') == 46.0\n",
            "E   assert 45.0 == 46.0",
        ),
        # an exception the docstring never mentions
        (
            "def test_a():\n    with pytest.raises(TypeError):\n        parse_percent('1%')\n",
            "E   Failed: DID NOT RAISE TypeError",
        ),
        # a function whose docstring documents no exception
        (
            "def test_a():\n    with pytest.raises(ValueError):\n        letter_grade(-1)\n",
            "E   Failed: DID NOT RAISE ValueError",
        ),
        # two public calls in one block: which one should have raised is ambiguous
        (
            "def test_a():\n    with pytest.raises(ValueError):\n"
            "        average([parse_percent('101%')])\n",
            "E   Failed: DID NOT RAISE ValueError",
        ),
    ],
)
def test_documented_exception_guard_stays_out_of_other_cases(
    test_src: str, failure: str
) -> None:
    spec = extract_spec_entries(Path("examples/grades.py").read_text(encoding="utf-8"))
    assert documented_raise_missing(test_src, failure, spec) is None


def test_unresolved_imports_flags_only_missing_modules(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "pkg" / "mod.py").write_text(
        "def f():\n    return 1\n", encoding="utf-8"
    )
    src = (
        "def test_a():\n"
        "    from mod import f\n"  # v6 grades run 3: module imported without its package
        "    from pkg.mod import f\n"
        "    from pkg.nope import g\n"
        "    import math\n"
        "    import os.path\n"
        "    import pytest\n"
        "    from . import helpers\n"  # relative: not checked
        "    assert f() == 1\n"
    )
    assert unresolved_imports(src, tmp_path) == ["mod", "pkg.nope"]
    assert (
        unresolved_imports("def test_a(:\n", tmp_path) == []
    )  # parse errors are handled elsewhere


def test_fix_cannot_add_an_import_that_does_not_resolve(tmp_path: Path) -> None:
    test_file = tmp_path / "test_grades.py"
    original = (
        "from examples.grades import parse_percent\n\n\n"
        "def test_a():\n    assert parse_percent('45%') == 46.0\n"
    )
    test_file.write_text(original, encoding="utf-8")
    p.STATE["test_path"] = test_file
    p.STATE["examples"] = []
    bad = (
        "def test_a():\n    from grades import parse_percent\n"
        "    assert parse_percent('45%') == 45.0\n"
    )
    out = p.replace_test_function("test_a", bad)
    assert out.startswith("rejected") and "grades" in out
    assert test_file.read_text(encoding="utf-8") == original
    good = "def test_a():\n    assert parse_percent('45%') == 45.0\n"
    assert p.replace_test_function("test_a", good) == "replaced test_a"


def test_report_keeps_the_first_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = "def test_a():\n    assert True\n"

    def fake_write(source, test_path, stats, approval, avoid=""):
        test_path.write_text(draft, encoding="utf-8")

    monkeypatch.setattr(p, "TESTS_DIR", tmp_path)
    monkeypatch.setattr(p, "write_tests", fake_write)
    monkeypatch.setattr(p, "pytest_run", lambda name: "exit_code=0\n1 passed in 0.01s")
    report = p.test(Path("examples/pricing.py"), lambda *_: True)
    assert report.first_draft == draft
