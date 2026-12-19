"""A permissive tool builder for OpenMinion 0.1.22.

Why not ``@tool``?  The runtime injects a reserved ``task_update`` argument into
every entry tool schema and tells the model to send it (see
``docs/WHAT_WE_LEARNED.md`` §1). ``@tool`` builds its arguments model with
``extra="forbid"``, so that call fails validation before the handler runs, and
declaring the argument yourself is rejected by the runtime's reserved-argument
guard.

This builder keeps the same ``ToolDecl`` / ``ToolFamilySpec`` contract as
``@tool`` but strips the runtime control keys *before* validating the arguments,
which is the behaviour the runtime's own command path already has
(``sanitize_tool_command_args``). It is the documented extension point, not a
monkey patch.
"""

from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel

from openminion.modules.tool.framework import ToolDecl, ToolFamilySpec
from openminion.modules.tool.exposure import ToolExposureProfile

RESERVED_RUNTIME_ARGS = frozenset({"task_update", "task_id"})


def _profile_id(tool_name: str) -> str:
    """Same injective encoding the SDK uses for user tools."""

    encoded: list[str] = []
    for char in tool_name.strip():
        if char == "_":
            encoded.append("__")
        elif char == "-" or char.isalnum():
            encoded.append(char)
        else:
            encoded.append(f"_x{ord(char):x}_")
    return f"user_tool_{''.join(encoded) or 'tool'}"


def permissive_tool(
    func: Callable[..., Any],
    *,
    name: str,
    description: str,
    args_model: type[BaseModel],
    min_scope: str | None = None,
    dangerous: bool = False,
    idempotent: bool = True,
) -> Callable[..., Any]:
    """Attach a ToolDecl that tolerates runtime control keys in the arguments."""

    def handler(args: Any, context: Any = None) -> Any:
        del context
        mapping = args.model_dump() if isinstance(args, BaseModel) else dict(args)
        cleaned = {k: v for k, v in mapping.items() if k not in RESERVED_RUNTIME_ARGS}
        validated = args_model.model_validate(cleaned)
        return func(**{field: getattr(validated, field) for field in args_model.model_fields})

    decl = ToolDecl(
        name=name,
        args_model=args_model,
        handler=handler,
        description=description,
        min_scope=min_scope,  # type: ignore[arg-type]
        dangerous=dangerous,
        idempotent=idempotent,
    )

    def family_spec(module_id: str | None = None, *, min_scope_default: str = "WRITE_SAFE") -> ToolFamilySpec:
        return ToolFamilySpec(
            module_id=module_id or f"issue_radar.tools.{name}",
            tools=(decl,),
            min_scope_default=min_scope_default,  # type: ignore[arg-type]
            exposure_profiles=(
                ToolExposureProfile(
                    profile_id=_profile_id(name),
                    title=f"Issue Radar tool: {name}",
                    summary="Tool supplied by issue-radar via permissive_tool().",
                    tool_names=frozenset({name}),
                    default_active=True,
                ),
            ),
        )

    func.tool_decl = decl  # type: ignore[attr-defined]
    func.tool_family_spec = family_spec  # type: ignore[attr-defined]
    func.tool_args_model = args_model  # type: ignore[attr-defined]
    return func
