"""Offline unit tests for MinionTest's deterministic parts (no model calls).

Run: uv run pytest unit_tests -q
"""

from pathlib import Path

import pytest

from miniontest import pipeline as p
from miniontest.tools import (
    MAX_TOOL_RESULT_CHARS,
    changes_documented_example,
    extract_call_deps,
    extract_examples,
    extract_spec_entries,
    function_source,
    replace_function,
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
