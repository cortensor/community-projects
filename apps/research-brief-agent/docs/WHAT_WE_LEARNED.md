# What We Learned — Research Brief Agent

Seven substantive findings are logged with reproduction steps, expected vs
actual behavior, and suggestions in `FEEDBACK-full.md`. The headlines:

1. **`gemini` is a setup preset, not a runtime provider kind.** A
   docs-shaped hand-written config fails bootstrap with "Unknown provider
   'gemini'"; the canonical shape (kind `openai` + Gemini `base_url` +
   `provider_identity`) is only discoverable by running `setup` and reading
   the file it generates.
2. **Default `schema_exposure: "stub_first"` breaks the quickstart flow.**
   Small SDK apps — and the repo's own `tool_agent.py` example — end in a
   disallowed-tool loop error delivered as turn text. Setting
   `schema_exposure: "full"` fixes both.
3. **User tool names can be shadowed by built-in tool aliases.** A tool
   named `web_search` normalizes to the built-in `web.search` ID and is
   unreachable; project-prefixing (`brief_search`) fixes it. A
   registration-time collision warning would save every new user this
   debugging cycle.
4. **Typed output is unreliable after a long tool trajectory.** Splitting
   research (tools, free text) from synthesis (no tools, typed output) is
   the reliable pattern — worth stating in the docs.
5. **Typed-output validation is all-or-nothing on field types.** One field's
   type drift (`limitations` as a string) discarded five correct,
   well-cited findings; a `mode="before"` validator is the app-side fix.
6. **Bracketed IPv6 entries in `no_proxy` crash provider checks** with an
   unrelated error.
7. **Minimal configs need console channel fields the docs never mention.**

Each finding in `FEEDBACK-full.md` includes reproduction steps, expected vs
actual behavior, safe evidence (captured run logs are preserved in the
source repo's `evidence/`), and a concrete suggestion.
