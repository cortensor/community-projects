"""One shared OpenMinion runtime for the project-local config.

Same boundary as the official openminion-app-template: this module owns the
`APIRuntime` and only uses public SDK imports (`Agent`, `APIRuntime`).
"""

from __future__ import annotations

from types import TracebackType
from typing import Any

from .paths import StarterPaths, use_project_home


class StarterRuntime:
    def __init__(self, paths: StarterPaths) -> None:
        if not paths.config.is_file():
            raise FileNotFoundError(f"No project config at {paths.config}. Run `starter init` first.")
        use_project_home(paths)
        from openminion import APIRuntime

        self.paths = paths
        self.runtime = APIRuntime.from_config_path(str(paths.config))

    def agent(self, **kwargs: Any) -> Any:
        from openminion import Agent

        return Agent(runtime=self.runtime, **kwargs)

    def close(self) -> None:
        self.runtime.close()

    def __enter__(self) -> "StarterRuntime":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
