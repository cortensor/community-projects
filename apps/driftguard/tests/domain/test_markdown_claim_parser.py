"""Unit tests for deterministic Markdown claim extraction."""

from driftguard.domain.markdown_claim_parser import extract_claims_from_markdown
from driftguard.domain.models import ClaimKind


def test_extracts_cli_import_and_path_claims_with_exact_lines() -> None:
    md = "\n".join(
        [
            "# Quickstart",
            "Read `docs/quickstart.md` first.",
            "```bash",
            "$ samplecli inspect --name demo --format json",
            "```",
            "```python",
            "from samplecli import AuditEngine, RunSummary",
            "```",
        ]
    )
    claims = extract_claims_from_markdown(md, "docs/quickstart.md", cli_binaries=("samplecli",))
    assert len(claims) == 4
    assert claims[0].kind == ClaimKind.REPO_PATH
    assert claims[0].line_number == 2
    assert claims[0].raw_text == "docs/quickstart.md"

    assert claims[1].kind == ClaimKind.CLI_COMMAND
    assert claims[1].line_number == 4
    assert claims[1].tokens == ["samplecli", "inspect", "--name", "demo", "--format", "json"]

    assert [c.tokens for c in claims[2:]] == [
        ["samplecli", "AuditEngine"],
        ["samplecli", "RunSummary"],
    ]


def test_ignores_placeholder_syntax() -> None:
    md = "\n".join(
        [
            "See `docs/<topic>/guide.md` or `scripts/*.py`.",
            "```bash",
            "samplecli inspect --name <project> [OPTIONS]",
            "```",
            "```python",
            "from samplecli import <Symbol>",
            "```",
        ]
    )
    claims = extract_claims_from_markdown(md, "README.md", cli_binaries=("samplecli",))
    assert len(claims) == 1
    assert claims[0].kind == ClaimKind.CLI_COMMAND
    assert claims[0].tokens == ["samplecli", "inspect", "--name", "<project>", "[OPTIONS]"]
