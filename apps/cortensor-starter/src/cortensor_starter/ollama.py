"""Tiny Ollama client: which models are pulled, can they call tools, how big is their window."""

from __future__ import annotations

import os

import httpx

# Families that call tools reliably enough for the example agent, best first.
# llama3.1 first: the only family this starter has run end to end (Dec 14 to 17 2026).
# Gemma 4 next: the family Cortensor is testing (passed the closure judge on Portal, not run locally).
PREFERRED_FAMILIES = ("llama3.1", "gemma4", "qwen3", "qwen2.5", "llama3.2", "mistral")

# OpenMinion 0.1.26 never sets num_ctx on Ollama requests, so each call gets the server's
# default window: 4,096 tokens unless the server sets OLLAMA_CONTEXT_LENGTH. Its act calls
# measured 4,366 to 4,468 tokens (2026-12-14, llama3.1:8b), and Ollama then drops the
# earliest messages without an error. The starter runs a variant with this window.
STARTER_NUM_CTX = 8192
OLLAMA_DEFAULT_NUM_CTX = 4096


def base_url() -> str:
    raw = os.environ.get("OLLAMA_HOST", "").strip() or "http://127.0.0.1:11434"
    if "://" not in raw:
        raw = f"http://{raw}"
    return raw.rstrip("/")


def list_models(client: httpx.Client) -> list[str]:
    """Return pulled model tags, for example ['llama3.1:8b']. Raises httpx errors."""
    response = client.get(f"{base_url()}/api/tags")
    response.raise_for_status()
    return sorted(str(item.get("name", "")) for item in response.json().get("models", []) if item.get("name"))


def capabilities(client: httpx.Client, model: str) -> list[str]:
    """Return the model's declared capabilities, for example ['completion', 'tools']."""
    response = client.post(f"{base_url()}/api/show", json={"model": model})
    response.raise_for_status()
    return [str(item) for item in response.json().get("capabilities", []) or []]


def model_num_ctx(client: httpx.Client, model: str) -> int | None:
    """The num_ctx set in the model's own parameters, or None when the server default applies."""
    response = client.post(f"{base_url()}/api/show", json={"model": model})
    response.raise_for_status()
    for line in str(response.json().get("parameters", "") or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "num_ctx" and parts[1].isdigit():
            return int(parts[1])
    return None


def loaded_context_length(client: httpx.Client, model: str) -> int | None:
    """The window a loaded model runs with right now (from /api/ps), or None if not loaded."""
    response = client.get(f"{base_url()}/api/ps")
    response.raise_for_status()
    for item in response.json().get("models", []) or []:
        if item.get("name") == model or item.get("model") == model:
            value = item.get("context_length")
            return int(value) if isinstance(value, int) else None
    return None


def context_variant_name(model: str, num_ctx: int = STARTER_NUM_CTX) -> str:
    """`llama3.1:8b` -> `llama3.1:8b-ctx8k`."""
    name, _, tag = model.partition(":")
    return f"{name}:{tag or 'latest'}-ctx{num_ctx // 1024}k"


def create_context_variant(client: httpx.Client, model: str, num_ctx: int = STARTER_NUM_CTX) -> str:
    """Create a variant of a pulled model with a larger window: same weights, no download.

    The same as a Modelfile with `FROM <model>` and `PARAMETER num_ctx <n>`.
    `ollama rm <variant>` removes it.
    """
    variant = context_variant_name(model, num_ctx)
    response = client.post(
        f"{base_url()}/api/create",
        json={"model": variant, "from": model, "parameters": {"num_ctx": num_ctx}, "stream": False},
        timeout=120.0,
    )
    response.raise_for_status()
    return variant


def family(tag: str) -> str:
    return tag.split(":", 1)[0].lower()


def pick_model(tags: list[str]) -> str | None:
    """Pick the best pulled model for tool calling, or None when nothing fits."""
    for wanted in PREFERRED_FAMILIES:
        matches = [tag for tag in tags if family(tag) == wanted]
        if matches:
            return sorted(matches)[0]
    return None
