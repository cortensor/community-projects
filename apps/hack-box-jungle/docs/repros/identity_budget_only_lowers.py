"""context.identity_budget.total_tokens can lower the instruction limit but not raise it.

The limit of the purpose (160 tokens for "decide") stays whatever you set. A larger
value only changes how the sections share that limit: here one section goes from its
usual 64 tokens to the whole 160, so more text is kept, and still not all of it.

No model, key or network needed:  python docs/repros/identity_budget_only_lowers.py
"""

from types import SimpleNamespace

from openminion import __version__
from openminion.modules.context.pack.identity import (
    apply_identity_budget,
    resolve_identity_budget_config,
)

RULES = "\n".join(f"{n}. Rule number {n} must reach the model." for n in range(1, 41))
DECIDE_CAP = 160  # identity_tokens for purpose "decide" in modules/context/schemas/budgets.py


def fit(text, tokens):
    limit = tokens * 4
    return (text, False) if len(text) <= limit else (text[:limit] + "\n...[truncated]", True)


print("openminion", __version__, "| instructions:", len(RULES), "characters")
for wanted in (None, 80, 1200):
    config = resolve_identity_budget_config(None if wanted is None else {"total_tokens": wanted})
    result = apply_identity_budget(
        identity=SimpleNamespace(text=RULES, sections={"mission": RULES}),
        cap_tokens=DECIDE_CAP, cfg=config, fit_to_budget=fit,
        estimate_tokens=lambda text: len(text) // 4,
    )
    print(f"total_tokens={wanted}: kept {len(result.text)} characters, truncated={result.truncated}, cap used={result.cap_tokens}")
