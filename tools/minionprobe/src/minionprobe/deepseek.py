"""DeepSeek compatibility for the pinned OpenMinion 0.1.27 OpenAI adapter."""

from __future__ import annotations

import json
from urllib.parse import urlsplit
from urllib.request import Request

from openminion import APIRuntime
from openminion.modules.llm.providers.openai.adapter import OpenAIProvider
from openminion.modules.llm.providers.transport.client import ProviderHTTPClient
from openminion.modules.llm.schemas import LLMResponse


class DeepSeekHTTPClient(ProviderHTTPClient):
    """Use non-thinking tool turns without modifying SDK prompts, results or grants."""

    def urlopen(self, request: Request, timeout: float | None = None):
        url = urlsplit(request.full_url)
        if (
            url.scheme == "https"
            and url.hostname == "api.deepseek.com"
            and url.path.endswith("/chat/completions")
            and request.data
        ):
            payload = json.loads(request.data)
            # This SDK does not replay DeepSeek reasoning_content across tool turns.
            payload["thinking"] = {"type": "disabled"}
            request.data = json.dumps(payload, ensure_ascii=False).encode()
        return super().urlopen(request, timeout)


def restore_answer_text(response: LLMResponse) -> LLMResponse:
    """Undo 0.1.27's recursive JSON decoding only on the judge's text field.

    The SDK's _normalize_submit_output_arguments parses JSON *inside*
    final_answer, but ClosureJudgment expects a string. Leave the judgment,
    actual tool arguments and all schema checks to OpenMinion.
    """
    for call in response.tool_calls:
        args = call.arguments
        if (
            call.name == "submit_output"
            and {"satisfied", "next_action"} <= args.keys()
            and isinstance(args.get("final_answer"), (dict, list))
        ):
            args["final_answer"] = json.dumps(args["final_answer"], ensure_ascii=False)
    return response


class DeepSeekProvider(OpenAIProvider):
    def __init__(self):
        super().__init__()
        self._http_client = DeepSeekHTTPClient()

    def complete(self, request, config):
        return restore_answer_text(super().complete(request, config))


class DeepSeekRuntime(APIRuntime):
    """Scope the transport to each SDK-created profile, including system prompt overrides."""

    def resolve_agent_service(self, agent_id=None, overrides=None):
        service = super().resolve_agent_service(agent_id, overrides=overrides)
        # 0.1.27 has no extra_body option. Replace only this runtime's unused client.
        registry = service._llm_runtime.client.llmctl.registry
        adapter = registry.get("openai")
        if not isinstance(adapter, DeepSeekProvider):
            adapter.close()
            registry._providers["openai"] = DeepSeekProvider()
        return service
