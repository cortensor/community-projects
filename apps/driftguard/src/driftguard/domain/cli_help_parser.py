"""Deterministic parser for argparse, Click, and Typer --help outputs."""

from __future__ import annotations

import re
from pydantic import BaseModel, Field

from driftguard.domain.markdown_claim_parser import is_placeholder_token

_LONG_FLAG_RE = re.compile(r"(?<![A-Za-z0-9_-])(--[A-Za-z0-9][A-Za-z0-9_-]*)")
_SHORT_FLAG_RE = re.compile(r"(?:^|[\s,\[])(-[A-Za-z0-9])(?=[\s,\]=])")
_SUBCOMMAND_LINE_RE = re.compile(r"^\s{2,8}([a-z][a-z0-9_-]{1,32})\s{2,}\S")
_BRACE_SUBCMDS_RE = re.compile(r"\{([a-z0-9_,-]+)\}")


class CliHelpSpec(BaseModel):
    """Structured options and subcommands extracted from --help text."""

    subcommands: set[str] = Field(default_factory=set)
    long_flags: set[str] = Field(default_factory=set)
    short_flags: set[str] = Field(default_factory=set)
    required_flags: set[str] = Field(default_factory=set)


def parse_cli_help(help_text: str) -> CliHelpSpec:
    """Parse flags, required options, and subcommands from CLI help text."""
    spec = CliHelpSpec()
    in_commands_section = False

    for line in help_text.splitlines():
        lowered = line.strip().lower()
        if lowered.startswith(("commands:", "subcommands:", "positional arguments:")):
            in_commands_section = True
        elif lowered.startswith(("options:", "optional arguments:", "usage:")):
            in_commands_section = False

        if lowered.startswith("usage:"):
            for brace_match in _BRACE_SUBCMDS_RE.finditer(line):
                for item in brace_match.group(1).split(","):
                    if item.strip():
                        spec.subcommands.add(item.strip())

        if in_commands_section:
            cmd_match = _SUBCOMMAND_LINE_RE.match(line)
            if cmd_match:
                spec.subcommands.add(cmd_match.group(1))

        line_long_flags = _LONG_FLAG_RE.findall(line)
        for flag in line_long_flags:
            spec.long_flags.add(flag)
        if "[required]" in lowered or "(required)" in lowered:
            for flag in line_long_flags:
                spec.required_flags.add(flag)

        for short_flag in _SHORT_FLAG_RE.findall(line):
            spec.short_flags.add(short_flag)

    return spec


def evaluate_cli_tokens(tokens: list[str], help_spec: CliHelpSpec) -> tuple[bool, str]:
    """Validate claimed CLI flags against parsed CliHelpSpec."""
    if not tokens:
        return False, "Empty CLI token sequence."

    used_flags: set[str] = set()
    unknown_flags: list[str] = []

    for tok in tokens[1:]:
        if is_placeholder_token(tok):
            continue
        if tok.startswith("--"):
            flag_name = tok.split("=", 1)[0]
            used_flags.add(flag_name)
            if help_spec.long_flags and flag_name not in help_spec.long_flags:
                unknown_flags.append(flag_name)
        elif tok.startswith("-") and len(tok) == 2 and tok != "-":
            used_flags.add(tok)
            if help_spec.short_flags and tok not in help_spec.short_flags:
                unknown_flags.append(tok)

    if unknown_flags:
        return False, f"Unknown flag(s): {', '.join(unknown_flags)}"

    missing_required = sorted(help_spec.required_flags - used_flags)
    if missing_required:
        return False, f"Missing required flag(s): {', '.join(missing_required)}"

    return True, "All claimed flags match parsed CLI help."
