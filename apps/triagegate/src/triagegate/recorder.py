"""Record one fact per attempted OpenMinion turn."""

from time import perf_counter

from openminion.api import AgentOutputValidationError
from openminion.modules.llm.providers.contracts import ProviderError
from openminion.services.runtime.ingress.types import TurnTimeoutError

from .models import GeneratedWith, RunFact
from .report import write_json


class RunRecorder:
    def __init__(self, session_id: str, generated_with: GeneratedWith):
        self.session_id = session_id
        self.generated_with = generated_with
        self.facts: list[RunFact] = []

    def run(self, agent, message, *, stage, issue_id, timeout, approval_callback=None):
        fact = RunFact(
            stage=stage, issue_id=issue_id, session_id=self.session_id,
            provider=self.generated_with.provider, model=self.generated_with.model,
        )
        start = perf_counter()
        try:
            with agent:
                result = agent.run(
                    message, timeout_seconds=timeout, approval_callback=approval_callback,
                )
            fact.run_id = result.run_id
            fact.stats = result.stats
            fact.run_state = result.run_state
            fact.respond_kind = result.metadata.get("respond_kind")
            return result
        except AgentOutputValidationError as exc:
            fact.error = "AgentOutputValidationError"
            fact.raw_text = exc.raw_text
        except ProviderError:
            fact.error = "ProviderError"
        except TurnTimeoutError:
            fact.error = "TurnTimeoutError"
        finally:
            fact.duration_s = perf_counter() - start
            self.facts.append(fact)
        return None

    def write(self, path):
        write_json(path, [fact.model_dump(mode="json") for fact in self.facts])
