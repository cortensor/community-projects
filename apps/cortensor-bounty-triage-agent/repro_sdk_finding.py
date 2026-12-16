"""Minimal reproducible proof of OpenMinion 0.1.27 config silent model drop."""

from openminion import OpenMinionConfig

print("=== Case 1: Setting model under agents.default (silently ignored) ===")
cfg_bug = OpenMinionConfig.from_dict(
    {
        "workspace": ".",
        "runtime": {"provider": "openai"},
        "agents": {
            "default": {
                "provider": "openai",
                "model": "my-custom-model",
            }
        },
        "providers": {
            "openai": {
                "type": "openai",
                "base_url": "http://127.0.0.1:7863/v1",
                "api_key": "demo-key",
            }
        },
    }
)
print(f"Expected model : my-custom-model")
print(f"Observed model : {cfg_bug.providers.openai.model}  <-- SILENT FALLBACK!")

print("\n=== Case 2: Workaround — setting model under providers.openai ===")
cfg_fix = OpenMinionConfig.from_dict(
    {
        "workspace": ".",
        "runtime": {"provider": "openai"},
        "agents": {"default": {"provider": "openai"}},
        "providers": {
            "openai": {
                "type": "openai",
                "model": "my-custom-model",
                "base_url": "http://127.0.0.1:7863/v1",
                "api_key": "demo-key",
            }
        },
    }
)
print(f"Observed model : {cfg_fix.providers.openai.model}  <-- WORKS!")

cfg_agent = OpenMinionConfig.from_dict({
    "workspace": ".",
    "runtime": {"provider": "openai"},
    "agents": {"default": {
        "provider": "openai",
        "provider_config_overrides": {"model": "my-custom-model"},
    }},
    "providers": {"openai": {"type": "openai", "model": "shared-default"}},
})
assert cfg_agent.agents["default"].provider_config_overrides["model"] == "my-custom-model"
assert cfg_agent.providers.openai.model == "shared-default"
print("Per-agent override retained independently of the shared default.")

print("\n=== Case 3: Legacy configuration migration guidance ===")
for key in ("provider", "agent"):
    try:
        OpenMinionConfig.from_dict({key: {"provider": "openai"}})
    except Exception as exc:
        if type(exc).__name__ != "ConfigError":
            raise
        print(f"{key} -> {exc}")
    else:
        print(f"{key} accepted by this SDK version")
