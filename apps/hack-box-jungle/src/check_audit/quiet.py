"""Turn off the freshness question of OpenMinion 0.1.27.

When the model calls a tool, OpenMinion holds that answer and first asks the model whether the
question depends on today's news (openminion#635). Our tools are local, so the answer is always no.
On Cortensor Portal that extra call failed every time we saw it, after 20 to 220 seconds, and a
finished report was lost while we waited. There is no setting to turn it off, so we replace the
function. The version is pinned in pyproject.toml, and a test fails if the call comes back.
"""

from openminion.modules.brain.bootstrap.freshness_classify import map_freshness_obligations
from openminion.modules.brain.loop import orchestration
from openminion.modules.brain.schemas.freshness import FreshnessContract, FreshnessDiagnostics


def _local_only(*_: object, **__: object):
    contract = FreshnessContract()
    diagnostics = FreshnessDiagnostics(
        classifier_mode="skipped_local_tools", classifier_model="", classified_at="", notes=[]
    )
    return contract, map_freshness_obligations(contract), diagnostics


orchestration.classify_request_freshness = _local_only
