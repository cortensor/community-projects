# Building Blocks Tested

What Anceps used from OpenMinion 0.1.27 (Python SDK), what worked, and what did not. Everything here was measured in a GitHub Codespace on Python 3.12, first with Groq models on 17 and 18 December 2026 and then with Anthropic's Claude models on 18 December 2026. These are single runs, not averages. The raw numbers and the runs that found nothing are in [MEASUREMENTS.md](https://github.com/Dominion116/anceps/blob/main/docs/MEASUREMENTS.md).

## How Anceps uses the SDK

Every agent in Anceps is an OpenMinion agent: a framer, four builders, a prober, a reader and an editor. All calls go through one function, `run_role`, in `server/anceps/runner_sdk.py`. Each role gets one tool to call (`submit_contract`, `submit_program`, `submit_inputs`, `submit_finding` or `propose_edit`) and the turn is stopped as soon as that tool has run. Ordinary code, not a model, then runs the programs in a sandbox, compares the answers and groups the splits.

## Blocks used

| Block | How we used it | Result |
| --- | --- | --- |
| Agent execution | Eight agents per run, each with its own role and tool | Worked. Real runs used 9 to 26 model requests each |
| Custom tools and `forced_tools` | One `submit_*` tool per role, forced | Worked on Haiku 5.5 and Haiku 4.5. Sonnet 5.5 refuses the extra forced-tool call OpenMinion makes (see below), but the turn still finished |
| Several models | Builders on three Claude models through agent profiles, set with `provider_config_overrides.model` | Worked. Anthropic reported the model we asked for on every call |
| Sessions | A new session per builder, one continuous session each for the reader and editor | Worked. Builders never saw each other's code |
| Approvals (`approval_callback`) | `propose_edit` is `dangerous=True`, so the spec cannot change until the person approves | Worked on Groq and on Claude. Refused: the tool did not run. Allowed: it ran |
| Cancelling a turn (`cancel_event`) | Stops a turn as soon as the `submit_*` tool has run | Needed. Without it one Groq turn used 21,772 tokens and 175 seconds instead of 4,426 tokens and 15 seconds |
| Errors (`ProviderError`, `TurnTimeoutError`) | Mapped to plain messages and one retry in a new session | Used in the app. We did not measure it on its own |
| Diagnostics | A setup check and a usage panel built from token counts | Used in the app. We did not measure it on its own |

## What did not work, or surprised us

- **Sonnet 5.5 refuses forced tools.** OpenMinion's extra "freshness" call forces a tool with `tool_choice: {type: "tool"}`. Sonnet 5.5 answers with a 400, three times per turn. The refused requests were not billed and the turn still finished. Haiku 5.5 and Haiku 4.5 accept the same call.
- **The Anthropic setup writes settings the new models reject.** It sets `temperature: 0.2` and `max_tokens: 1024`. Sonnet 5.5 and Haiku 5.5 refuse any temperature except the default, and they think before they answer, so 1,024 tokens is too few. We clear the temperature and raise `max_tokens` to 16,000 after setup.
- **Setup needs the key to exist.** `openminion setup` refuses to run without `ANTHROPIC_API_KEY` set, yet it stores only the variable's name. Our setup script uses a placeholder when the key is absent, and we confirmed the placeholder is not written to the config.
- **Memory capture is on by default.** It adds model calls with their own schema. On Groq these failed with `tool_use_failed`, so we turn memory off for our agents.
- **A tool marked only `idempotent=True` was treated as a write** and stopped for confirmation. Our read and submit tools use `min_scope="READ_ONLY"`.
- **A model sometimes does not call the tool.** Haiku 5.5 once replied in plain text, and a Groq model sometimes wrote its tool call as text. In Anceps a step succeeds only when our tool really ran, otherwise it is retried once in a new session.
- **Retries on rate limits (Groq).** Retries on `429` came less than a second apart and ignored the "try again in" time, so we space turns ourselves with a limiter.

## Not tested

- Delegation with `subagent`, which we left out of version 1.
- Cortensor Portal and Gemma4. We did not have access.
- Memory beyond turning it off.
