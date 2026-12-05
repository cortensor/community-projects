# What We Learned — Actionable Feedback for OpenMinion 0.1.25

While building and testing `cortensor-pr-guardian` on **Windows 11 + Python 3.12.10** with **`openminion==0.1.25`**, we encountered 5 concrete friction points and edge cases. Each finding includes a minimal reproduction and a suggested improvement for the OpenMinion SDK team.

---

## 1. Bug / Sharp Edge: `AgentProfileConfig.name` vs `config.agents` Key Causes `UnknownProfileError`
- **What happened:** When configuring `OpenMinionConfig` with a dictionary key `"pr_guardian"` and a human-readable display name `AgentProfileConfig(name="Cortensor PR Guardian", provider="echo")`, calling `agent.run(...)` raised:
  ```text
  openminion.base.config.base.UnknownProfileError:
  Unknown agent profile 'Cortensor PR Guardian'. Valid profiles: 'pr_guardian'.
  ```
- **Minimal Repro:**
  ```python
  cfg = OpenMinionConfig(
      default_agent="pr_guardian",
      storage=StorageConfig(path="state/test.db"),
      agents={"pr_guardian": AgentProfileConfig(name="Cortensor PR Guardian", provider="echo")},
  )
  runtime = APIRuntime.from_config(config=cfg, home_root=Path("."), data_root=Path("."))
  with Agent(name="cortensor-pr-guardian", runtime=runtime) as agent:
      agent.run("hello")  # Fails resolving 'Cortensor PR Guardian' in config.agents
  ```
- **Workaround:** Set `AgentProfileConfig(name="pr_guardian", ...)` to match the exact dictionary key AND pass `agent_id="pr_guardian"` explicitly to `Agent(...)`.
- **Suggested Fix:** Keep `agent_id` (dict key) strictly separate from `display_name` (`AgentProfileConfig.name`), and never pass `profile.name` back into `resolve_agent_config(config, agent_id=...)`.

---

## 2. Asymmetric Signatures Between `APIRuntime.from_config()` and `from_config_path()`
- **What happened:** `APIRuntime.from_config_path("agents.json")` accepts a single positional string and defaults `home_root`/`data_root`. In contrast, `APIRuntime.from_config(cfg)` raises `TypeError: from_config() takes 1 positional argument but 2 were given` because `config`, `home_root`, and `data_root` are all required keyword-only parameters.
- **Impact:** Builders writing programmatic tests or zero-file-config SDK apps hit an unexpected `TypeError` on the very first call.
- **Suggested Fix:** Allow `APIRuntime.from_config(config, *, home_root=None, data_root=None)` with sensible defaults (e.g., `Path.cwd() / ".openminion"` or `platformdirs`) matching `from_config_path()`.

---

## 3. Heavy Cold-Start Bootstrap (106 Built-In Tools Loaded for Minimal SDK Agents)
- **What happened:** Even when instantiating a minimal custom agent with 5 local `@tool` functions on the `echo` provider, `APIRuntime` logs registration of **106 built-in tools** (Kubernetes, IaC, GitOps, Playwright, Scrapling, Firecrawl, Weather, etc.) and runs 10+ SQLite/Alembic migrations, taking **~5–7 seconds per fresh test runtime** on Windows.
- **Impact:** Slows down tight TDD loops (`pytest`) and increases tool-schema surface area for focused single-purpose agents.
- **Suggested Fix:** Add a `minimal=True` or `builtin_tools="none"` preset on `APIRuntime.from_config()` / `Agent(...)` so focused SDK apps only register the tools they explicitly pass in `tools=[...]`.

---

## 4. OpenRouter `tool_call_strategy: "hybrid"` vs `"native"` & Provider Support
- **Live Finding:** On OpenRouter free tool-calling models (`nvidia/nemotron-3.5-lightning:free`), the default `tool_call_strategy="hybrid"` returned `200 OK` across 3 turns but ended with `"I could not safely update the task conditions. Please restate the current task and its required conditions."` Switching to `tool_call_strategy="native"` with `nvidia/nemotron-3.5-super-vl:free` immediately resolved this and produced a complete **8/8 READY** tool-backed audit (`run_id=60679b93e10c408c808be2423b73bc48`).
- **Rate-limit handling worked:** Testing `google/gemma-4-26b-a4b-it:free` during upstream 429 congestion cleanly surfaced `ProviderError: RATE_LIMITED` with actionable guidance.
- **Provider gap:** Native Google AI Studio (`gemini`) is not yet a first-class field in `ProvidersConfig` (builders must route via OpenRouter).
- **Suggested Fix:** Document `tool_call_strategy="native"` for OpenRouter tool-calling models in the quickstart, and add a first-class `gemini` entry to `ProvidersConfig`.

---

## 5. What Worked Really Well
- **`@tool(min_scope="READ_ONLY", idempotent=True)`** is super clean: decorated functions stay plain callable Python functions for unit testing while exposing permission metadata to the runtime.
- **Top-level `openminion.__all__`** is concise and well-curated (`Agent`, `APIRuntime`, `tool`, `MemoryBundle`, `OpenMinionConfig`, `ProviderError`, `TurnTimeoutError`).
- **Windows + Python 3.12 compatibility:** Installation via `pip install openminion==0.1.25` succeeded on the first try with prebuilt wheels (`pydantic-core`, `cryptography`, `SQLAlchemy`, `Pillow`) and zero C++ build-tool errors.
