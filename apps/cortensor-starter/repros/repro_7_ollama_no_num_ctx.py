"""Repro: OpenMinion never sets Ollama's context window, and its config cannot set it.

`OllamaProvider.complete()` fills `options` with temperature, top_p, num_predict and stop
only. Without `num_ctx`, Ollama uses its server default, 4,096 tokens on Ollama 0.22.1
unless the server sets OLLAMA_CONTEXT_LENGTH. A longer prompt is cut from the front
without an error. `OllamaProviderConfig` has no field for it, and
`provider_config_overrides` rejects unknown fields, so a config cannot add it either.

Measured on Dec 14 2026 (OpenMinion 0.1.26, Ollama 0.22.1, llama3.1:8b, a logging proxy in
front of Ollama, true sizes from replaying each request with num_ctx 32768): act calls of
4,366, 4,401 and 4,468 tokens were evaluated as 3,685, 3,720 and 3,788 tokens on the
default window, consistent with dropping the earliest messages, which hold the user's
request. On a variant of the same model with num_ctx 8192, act calls of 4,371 to 4,489
tokens were evaluated whole.

No model is called: the HTTP post is replaced to capture the payload.
Run: uv run python repros/repro_7_ollama_no_num_ctx.py   (exit 0 means it reproduced)
"""

from __future__ import annotations

from dataclasses import fields

from openminion.base.config.providers import OllamaProviderConfig
from openminion.base.config.runtime.profile import _apply_provider_config_patch
from openminion.modules.llm.providers.ollama import adapter
from openminion.modules.llm.schemas import LLMRequest

captured: dict = {}


def fake_post(**kwargs):
    captured.update(kwargs["payload"])
    return {"message": {"role": "assistant", "content": "ok"}, "done": True}


adapter._http_json_post = fake_post
request = LLMRequest(
    model="llama3.1:8b",
    messages=[{"role": "user", "content": "hi"}],
    temperature=0.2,
    max_output_tokens=512,
)
adapter.OllamaProvider().complete(request, {"base_url": "http://127.0.0.1:11434"})
options = captured.get("options", {})
print("options sent to /api/chat:", options)

config_fields = sorted(field.name for field in fields(OllamaProviderConfig))
print("OllamaProviderConfig fields:", ", ".join(config_fields))
try:
    _apply_provider_config_patch(provider_name="ollama", provider_config=OllamaProviderConfig(), patch={"num_ctx": 8192})
    patch_result = "accepted"
except Exception as exc:  # noqa: BLE001 - the error type is part of the evidence
    patch_result = f"{type(exc).__name__}: {str(exc)[:110]}..."
print("provider_config_overrides {'num_ctx': 8192}:", patch_result)

if "num_ctx" not in options and "num_ctx" not in config_fields and patch_result != "accepted":
    print("REPRODUCED: no num_ctx is sent, and no config field can set it.")
    raise SystemExit(0)
print("Not reproduced.")
raise SystemExit(1)
