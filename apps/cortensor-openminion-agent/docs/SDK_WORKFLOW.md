# OpenMinion SDK Workflow

1. `main.py` takes a topic and builds an `openminion.Agent` with
   `instructions`, `output_type=Brief` (pydantic), `config_path`
   (`agents-gemini.json` for the verified run, `agents.json` default),
   `agent_id="brief-agent"`, and two custom tools.
2. Tools are plain Python functions registered with
   `@tool(min_scope="READ_ONLY", idempotent=True)`:
   `search_web` (Bing HTML) and `fetch_url` (public-URL-guarded GET).
   Both return `{"data": ..., "retrieved_at": "<UTC ISO>"}` so the SDK
   freshness verifier sees dated evidence, and record every URL they
   return (`recorded_urls()` / `fetched_urls()`).
3. The model searches, opens the most relevant pages, and answers in
   Markdown prose (a JSON-object final answer breaks the closure judge —
   see `WHAT_WE_LEARNED.md` §8). App code parses the prose back into a
   `Brief` and attaches citations only from tool-returned URLs, pages
   actually opened first.
4. Output: one cited research brief as Markdown + JSON in `output/`.
   No wallet, no spending, read-only tools.
