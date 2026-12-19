"""#526 Handoff always ends at a policy confirmation; Handoff cannot declare the handoff's risk.

Bug signal: the default action policy returns REQUIRE_CONFIRM / UNKNOWN_REVERSIBILITY for
transfer_to_<peer>, and Handoff has no risk fields. Fixed: Handoff accepts risk metadata
(min_scope/idempotent) and a READ_ONLY handoff is allowed, or the default handoff is allowed.
Source: reporter's offline snippet (issue body) adapted.
"""
import dataclasses
import sys
import tempfile
from pathlib import Path

from openminion import Handoff
from openminion.api.handoff import build_delegate_family_spec
from openminion.base.config import OpenMinionConfig
from openminion.modules.policy.runtime.action_policy import build_action_policy_service
from openminion.modules.tool.framework import build_registrar
from openminion.modules.tool.registry import ToolRegistry


class Peer:
    name = "researcher"
    instructions = "Research one bounded question."

    def run(self, message):
        raise AssertionError("not reached")


fields = {f.name for f in dataclasses.fields(Handoff)} if dataclasses.is_dataclass(Handoff) else set()
kwargs = {}
if "min_scope" in fields:
    kwargs["min_scope"] = "READ_ONLY"
if "idempotent" in fields:
    kwargs["idempotent"] = True

reg = ToolRegistry()
build_registrar(build_delegate_family_spec([Handoff(target=Peer(), **kwargs)])).register(reg)
with tempfile.TemporaryDirectory() as d:
    pol = build_action_policy_service(config=OpenMinionConfig(), tool_registry=reg, data_root=Path(d))
    r = pol.check({"tool": "transfer_to_researcher", "method": "default", "args": {"message": "hi"}}, {})
    pol.close()
decision = str(getattr(r.decision, "value", r.decision))
desc = f"decision={decision} reason={r.reason_code} risk={r.risk.risk_class}/{r.risk.reversibility} handoff_kwargs={kwargs}"
if "CONFIRM" in decision.upper():
    print(f"BUG: {desc}")
    sys.exit(1)
if "ALLOW" in decision.upper():
    print(f"FIXED: {desc}")
    sys.exit(0)
print(f"unexpected: {desc}")
sys.exit(2)
