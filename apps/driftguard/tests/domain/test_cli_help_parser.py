"""Unit tests for argparse/Click/Typer --help parsing and token evaluation."""

from driftguard.domain.cli_help_parser import evaluate_cli_tokens, parse_cli_help

ARGPARSE_HELP = """
usage: samplecli inspect [-h] --name NAME [--format {text,json}]

options:
  -h, --help            show this help message and exit
  --name NAME           Project name (required)
  --format {text,json}  Output format
"""


def test_parses_flags_and_required_options() -> None:
    spec = parse_cli_help(ARGPARSE_HELP)
    assert "--name" in spec.long_flags
    assert "--format" in spec.long_flags
    assert "-h" in spec.short_flags
    assert "--name" in spec.required_flags


def test_detects_unknown_and_missing_required_flags() -> None:
    spec = parse_cli_help(ARGPARSE_HELP)

    ok_valid, _ = evaluate_cli_tokens(["samplecli", "inspect", "--name", "demo", "--format", "json"], spec)
    assert ok_valid is True

    ok_placeholder, _ = evaluate_cli_tokens(["samplecli", "inspect", "--name", "<project>"], spec)
    assert ok_placeholder is True

    ok_unknown, msg_unknown = evaluate_cli_tokens(
        ["samplecli", "inspect", "--name", "demo", "--unknown-flag"], spec
    )
    assert ok_unknown is False
    assert "--unknown-flag" in msg_unknown

    ok_missing, msg_missing = evaluate_cli_tokens(["samplecli", "inspect", "demo"], spec)
    assert ok_missing is False
    assert "--name" in msg_missing
