"""OpenMinion session setup for one ask/bench run.

Everything the SDK needs is prepared here, in one place, and kept inside the
project directory:

* an isolated ``OPENMINION_HOME`` (``.rr/openminion``) so a demo never touches
  the operator's own skill store;
* the capture proxy on ``127.0.0.1``, which is where the provider ``base_url``
  points;
* an ``agents.json`` whose default agent uses ``openai`` with that base URL.

The proxy is what makes the run measurable: the SDK's skill selection and
prompt assembly happen inside the runtime, and the request body is the only
honest record of what the model saw.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
from typing import Iterator

from .capture_proxy import CaptureProxy
from .sdk import SkillSDK


@dataclass
class SDKRun:
    proxy: CaptureProxy
    sdk: SkillSDK
    config_path: str

    @property
    def base_url(self) -> str:
        return self.proxy.base_url


@contextmanager
def sdk_run(
    project_root: str | Path,
    *,
    mode: str = "fixture",
    upstream: str | None = None,
    model: str = "fixture-model",
    home: str | None = None,
) -> Iterator[SDKRun]:
    root = Path(project_root).resolve()
    home_path = Path(home) if home else root / ".rr" / "openminion"
    os.environ.setdefault("USER", "runbook-router")
    os.environ.setdefault("LOGNAME", os.environ["USER"])
    with CaptureProxy(mode=mode, upstream=upstream) as proxy:
        sdk = SkillSDK(home_path)
        config_path = sdk.ensure_config(base_url=proxy.base_url, model=model)
        yield SDKRun(proxy=proxy, sdk=sdk, config_path=str(config_path))
