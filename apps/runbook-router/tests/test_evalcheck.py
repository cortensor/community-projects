"""Dataset consistency checks and the packaged CLI wrappers."""

from __future__ import annotations

from pathlib import Path

from runbook_router.evalcheck import validate_dataset


def test_dataset_matches_the_shipped_runbooks(dataset, all_documents):
    assert validate_dataset(dataset, all_documents) == []


def test_broken_must_quote_is_reported(dataset, all_documents):
    broken = {
        **dataset,
        "items": [
            {
                "id": "Q01",
                "question": "q",
                "expected": {
                    "status": "answered",
                    "targets": [
                        {
                            "skill": "rb-01-payment-webhook-500",
                            "heading": "Triage (first 5 minutes)",
                            "must_quote": ["this sentence is not in the runbook"],
                        }
                    ],
                },
                "conditions": ["s20"],
            }
        ],
    }
    problems = validate_dataset(broken, all_documents)
    assert any("must_quote" in problem for problem in problems)


def test_missing_heading_is_reported(dataset, all_documents):
    broken = {
        **dataset,
        "items": [
            {
                "id": "Q01",
                "question": "q",
                "expected": {
                    "status": "answered",
                    "targets": [
                        {"skill": "rb-01-payment-webhook-500", "heading": "No such heading", "must_quote": []}
                    ],
                },
                "conditions": ["s20"],
            }
        ],
    }
    problems = validate_dataset(broken, all_documents)
    assert any("is not a heading" in problem for problem in problems)


def test_item_condition_must_contain_its_target(dataset, all_documents):
    broken = {
        **dataset,
        "items": [
            {
                "id": "Q03",
                "question": "q",
                "expected": {
                    "status": "answered",
                    "targets": [
                        {"skill": "rb-02-db-pool-exhaustion", "heading": "Triage (first 5 minutes)", "must_quote": []}
                    ],
                },
                "conditions": ["s3"],
            }
        ],
    }
    problems = validate_dataset(broken, all_documents)
    assert any("is not in that set" in problem for problem in problems)


def test_cli_validate_exit_code_is_zero(capsys):
    from runbook_router.cli import main

    root = Path(__file__).resolve().parents[1]
    assert main(["validate", "--root", str(root)]) == 0
    assert "OK: dataset matches runbooks" in capsys.readouterr().out


def test_cli_selftest_passes_offline(capsys):
    from runbook_router.cli import main

    root = Path(__file__).resolve().parents[1]
    assert main(["selftest", "--root", str(root)]) == 0
    assert "SELFTEST OK" in capsys.readouterr().out


def test_cli_ask_prints_markdown(capsys):
    from runbook_router.cli import main

    root = Path(__file__).resolve().parents[1]
    code = main(
        [
            "ask",
            "The payment provider says our webhook endpoint is returning 500s. What do I check first?",
            "--root",
            str(root),
            "--no-ledger",
            "--out",
            "",
        ]
    )
    output = capsys.readouterr().out
    assert code == 0
    assert "ANSWERED" in output
    assert "Citations" in output
