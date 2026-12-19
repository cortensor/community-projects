# Evidence note: draft comment for openminion/openminion issue #777

Status: drafted, not filed. Type: comment on an existing issue.
The comment text is everything between the two rules. The notes after the second rule are ours and stay here.

#777 is the right place. Its title is "llm: measured redundant calls per turn (reflect on no-work turns, duplicate freshness classify, judge on plain answers)"; it is open, labelled `enhancement`, `area:brain`, `status:maintainer-investigation`.

What the thread already holds, so the comment does not repeat it:

- Purpose counts for four prompts on dev `e0aa4b8d`, read from `llm_call_counts_by_purpose`.
- The reporter withdrew the duplicate `freshness_classify` finding: the second request is the schema-repair retry for an invalid classifier reply.
- The maintainer asked for a minimal scripted harness, per-call provenance, and a clear split between "semantic-purpose totals, budget counters, schema-repair attempts and physical provider requests".
- The reporter then measured one plain answer at one model call through `BrainRunner.step`, withdrew "every plain answer pays a judge", and said the remaining shapes need the full turn driver against a local stub provider, which did not exist yet.

What the comment adds: that harness for plain-answer turns, driven through the public `Agent.run` on the released wheel and counting physical requests on the wire, with each request attributed by a control and not by its purpose name.

**Comment for:** #777

---

Adding a wire-level measurement for plain-answer turns, since the thread asks to separate purpose totals, schema-repair attempts and physical provider requests. There is no proposal in this comment.

**Setup.** openminion 0.1.27 from PyPI, Python 3.12.16, macOS 26.2 arm64. Each row is one `Agent(instructions="Be brief.").run(message)` turn through the public API, with a fresh session and the config written by `openminion setup --provider custom-openai-compatible` in an isolated `OPENMINION_HOME`. The provider is a local scripted OpenAI-compatible endpoint that records every request body, so "requests" below are physical HTTP requests. The harness is 89 lines, runs offline, and is at the end with its raw output.

**Result.** The two messages are `say hi` (6 characters) and `the nightly build failed twice, then passed` (43 characters).

| Message | Scripted replies | Requests on the wire, in order | `llm_calls_count` and counts by purpose |
| --- | --- | --- | --- |
| 6 chars | entry: plain text; classifier: plain text | entry, freshness_classify, freshness_classify (repair) | 3: entry 1, freshness_classify 2 |
| 6 chars | entry: plain text; classifier: valid `submit_output` | entry, freshness_classify | 2: entry 1, freshness_classify 1 |
| 6 chars | entry: `respond(answer, freshness)` call | entry | 1: entry 1 |
| 43 chars | entry: plain text; classifier: plain text | fact_extraction, entry, freshness_classify, freshness_classify (repair) | 4: entry 1, freshness_classify 2, reflect 1 |
| 43 chars | entry: plain text; classifier: valid `submit_output` | fact_extraction, entry, freshness_classify | 3: entry 1, freshness_classify 1, reflect 1 |
| 43 chars | entry: `respond(answer, freshness)` call | fact_extraction, entry | 2: entry 1, reflect 1 |
| 43 chars, `brain.auto_fact_extraction.enabled=false` | entry: plain text; classifier: plain text | entry, freshness_classify, freshness_classify (repair) | 3: entry 1, freshness_classify 2 |
| same | entry: plain text; classifier: valid `submit_output` | entry, freshness_classify | 2: entry 1, freshness_classify 1 |
| same | entry: `respond(answer, freshness)` call | entry | 1: entry 1 |

**What this separates.**

1. Physical requests equal `llm_calls_count` and the sum of `llm_call_counts_by_purpose` in all nine rows. A schema-repair attempt is a physical request and is counted under its purpose: `freshness_classify: 2` is one attempt plus one repair.
2. The request counted as `reflect` on these turns is automatic fact extraction, not success-memory reflection. It is sent before the entry request with a forced `submit_output` tool, it is absent for the 6-character message (`min_user_message_chars` is 8), and it disappears when `brain.auto_fact_extraction.enabled=false` is the only change. That agrees with `docs/turn-budgets.md`, which gives the extraction call the `reflect` model tier. No row shows any other request counted as `reflect`, so in these runs a plain-answer turn made no success-memory reflection request before `Agent.run` returned. I cannot run dev `e0aa4b8d`, so I am not saying what the `reflect 1` in the original `what is 2+2` row (11 characters) was. The same one-setting control would tell.
3. `freshness_classify` appears only when the entry reply is plain text without the `respond(answer, freshness)` carrier, which is the fallback reported in #635. The second one appears only when the classifier's own reply fails its schema, which is the repair already identified in item 2 of the issue. So a scripted provider that answers every request with plain text measures 4 requests for a turn that takes 2 with conforming replies. Our own first count made that mistake.

**Request sizes** for the four-request row, in characters of JSON:

| Request | Total | System messages | Tool schemas |
| --- | --- | --- | --- |
| fact_extraction | 7,221 | 5,262 | 1,436 (1 tool) |
| entry | 44,858 | 18,175 | 26,002 (8 tools) |
| freshness_classify | 2,841 | 1,219 | 1,221 (1 tool) |
| freshness_classify (repair) | 3,393 | 1,769 | 1,221 (1 tool) |

The four requests total 58,313 characters. The entry request's eight control-tool schemas are 58% of that request: `tool_request` 2,544, `respond` 2,356, `coding` 3,667, `plan` 6,016, `research` 3,707, `decompose` 3,016, `clarify` 2,347, `review_diff` 2,333. Item 4 of the issue reports tool-schema payloads of 113 to 1,910 characters in requests of 25k to 30k, on a different commit and harness. I have not reconciled the two and am only reporting what this harness saw on 0.1.27.

**Not claimed.** No live model. No token or cost figures, because the stub reports no usage. Nothing about how often a real model returns the `respond` carrier or a valid classifier payload. Nothing about tool-using turns, `act` or `judge`. Sizes move by a few characters with the message and the working directory.

<details>
<summary>Harness and raw output</summary>

```python
# Model requests per Agent.run turn, counted at an offline OpenAI-compatible stub (no network).
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from openminion import Agent

FRESH = {"domain": "general", "time_sensitive": False, "needs_live_data": False}
FRESH |= {"needs_sources": False, "needs_exact_date": False, "answer_mode": "local_only"}
MODES = {"A": "entry reply: plain text; classifier reply: plain text (schema-invalid)"}
MODES |= {"B": "entry reply: plain text; classifier reply: valid submit_output call"}
MODES |= {"C": "entry reply: respond(answer, freshness) tool call"}
SHORT, LONG = "say hi", "the nightly build failed twice, then passed"
seen, mode = [], ["A"]


def kind(request):  # name a request by what is on the wire
    system = request["messages"][0]["content"]
    if request["tool_choice"] == "auto":
        return "entry"
    if "freshness-routing classifier" not in system:
        return "fact_extraction"
    return "freshness_classify" + ("(repair)" if "previous response did not" in system else "")


def call(name, arguments):
    function = {"name": name, "arguments": json.dumps(arguments)}
    return {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": function}]}


def reply(request):  # the scripted model
    what = kind(request)
    if what == "fact_extraction":
        return call("submit_output", {"items": []})
    if what == "entry" and mode[0] == "C":
        return call("respond", {"answer": "hi", "freshness": FRESH})
    if what.startswith("freshness") and mode[0] == "B":
        return call("submit_output", {**FRESH, "confidence": 0.9})
    return {"content": "hi"}


class StubModel(BaseHTTPRequestHandler):
    def do_POST(self):
        seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        body = json.dumps({"choices": [{"message": reply(seen[-1])}]})
        self.wfile.write(b"HTTP/1.0 200 OK\r\n\r\n" + body.encode())


def measure(label, message):  # one fresh-session turn per reply shape
    turns = {}
    for mode[0], description in MODES.items():
        seen.clear()
        with Agent(instructions="Be brief.", session_id=f"s{time.time_ns()}") as agent:
            metadata = agent.run(message).metadata
        counts = json.loads(metadata["llm_call_counts_by_purpose"])
        counts = {purpose: n for purpose, n in counts.items() if n}
        print(f"{label} | {description}")
        print(f"   {len(seen)} requests on the wire: {', '.join(kind(r) for r in seen)}")
        print(f"   llm_calls_count={metadata['llm_calls_count']} by purpose: {counts}")
        turns[mode[0]] = list(seen)
    return turns


stub = HTTPServer(("127.0.0.1", 0), StubModel)
threading.Thread(target=stub.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as home:  # isolated OPENMINION_HOME pointed at the stub
    os.environ.update(OPENMINION_HOME=home, OPENAI_COMPATIBLE_API_KEY="offline")
    cli = [sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible"]
    cli += ["--model", "stub", "--no-chat", "--base-url", f"http://127.0.0.1:{stub.server_port}/v1"]
    subprocess.run(cli, capture_output=True, check=True)
    measure(f"{len(SHORT):>2}-char message", SHORT)
    turns = measure(f"{len(LONG):>2}-char message", LONG)
    print(f"requests of the {len(LONG)}-char turn, first reply shape, in chars of JSON:")
    for request in turns["A"]:
        system = sum(len(m["content"]) for m in request["messages"] if m["role"] == "system")
        tools = {t["function"]["name"]: len(json.dumps(t)) for t in request["tools"]}
        print(f"   {kind(request):<26} total={len(json.dumps(request)):>5} system={system:>5}")
        print(f"      tool schemas={len(json.dumps(request['tools'])):>5} {tools}")
    config = Path(home, ".openminion", "agents.json")  # control: change one setting
    settings = json.loads(config.read_text())
    settings.setdefault("brain", {})["auto_fact_extraction"] = {"enabled": False}
    config.write_text(json.dumps(settings))
    measure(f"{len(LONG)}-char message, brain.auto_fact_extraction.enabled=false", LONG)
```

```
 6-char message | entry reply: plain text; classifier reply: plain text (schema-invalid)
   3 requests on the wire: entry, freshness_classify, freshness_classify(repair)
   llm_calls_count=3 by purpose: {'entry': 1, 'freshness_classify': 2}
 6-char message | entry reply: plain text; classifier reply: valid submit_output call
   2 requests on the wire: entry, freshness_classify
   llm_calls_count=2 by purpose: {'entry': 1, 'freshness_classify': 1}
 6-char message | entry reply: respond(answer, freshness) tool call
   1 requests on the wire: entry
   llm_calls_count=1 by purpose: {'entry': 1}
43-char message | entry reply: plain text; classifier reply: plain text (schema-invalid)
   4 requests on the wire: fact_extraction, entry, freshness_classify, freshness_classify(repair)
   llm_calls_count=4 by purpose: {'entry': 1, 'freshness_classify': 2, 'reflect': 1}
43-char message | entry reply: plain text; classifier reply: valid submit_output call
   3 requests on the wire: fact_extraction, entry, freshness_classify
   llm_calls_count=3 by purpose: {'entry': 1, 'freshness_classify': 1, 'reflect': 1}
43-char message | entry reply: respond(answer, freshness) tool call
   2 requests on the wire: fact_extraction, entry
   llm_calls_count=2 by purpose: {'entry': 1, 'reflect': 1}
requests of the 43-char turn, first reply shape, in chars of JSON:
   fact_extraction            total= 7221 system= 5262
      tool schemas= 1436 {'submit_output': 1434}
   entry                      total=44858 system=18175
      tool schemas=26002 {'tool_request': 2544, 'respond': 2356, 'coding': 3667, 'plan': 6016, 'research': 3707, 'decompose': 3016, 'clarify': 2347, 'review_diff': 2333}
   freshness_classify         total= 2841 system= 1219
      tool schemas= 1221 {'submit_output': 1219}
   freshness_classify(repair) total= 3393 system= 1769
      tool schemas= 1221 {'submit_output': 1219}
43-char message, brain.auto_fact_extraction.enabled=false | entry reply: plain text; classifier reply: plain text (schema-invalid)
   3 requests on the wire: entry, freshness_classify, freshness_classify(repair)
   llm_calls_count=3 by purpose: {'entry': 1, 'freshness_classify': 2}
43-char message, brain.auto_fact_extraction.enabled=false | entry reply: plain text; classifier reply: valid submit_output call
   2 requests on the wire: entry, freshness_classify
   llm_calls_count=2 by purpose: {'entry': 1, 'freshness_classify': 1}
43-char message, brain.auto_fact_extraction.enabled=false | entry reply: respond(answer, freshness) tool call
   1 requests on the wire: entry
   llm_calls_count=1 by purpose: {'entry': 1}
```

</details>

---

## Our notes (not part of the comment)

- Tracked by: `tests/integration/test_stub_agent.py::test_requests_per_turn_depend_on_how_the_model_replies`.
- That canary pins three reply shapes, each for a real message and for a two-word one: 4 and 3 requests when the entry reply is plain text and the classifier reply fails its schema, 3 and 2 with a valid classifier reply, 2 and 1 with the `respond` carrier. Anything in our own docs that says "OpenMinion makes four model requests per message" should say "up to four, with a model that ignores the entry and classifier contracts".
- The earlier figure of a system prompt of about 17k characters: the entry request has two system messages, 1,257 and 16,918 characters, 18,175 together. The eight tool schemas add 26,002 on top, which the earlier figure did not count.
- Harness file: `docs/upstream/repro/issue777_requests_per_turn.py`. Run from the project root with `uv run python docs/upstream/repro/issue777_requests_per_turn.py`. It takes about a minute. The script above is that file, byte for byte. It uses a temp `OPENMINION_HOME`; `~/.openminion` did not exist before or after the runs.
- Related upstream items, checked 2026-12-18:
  - #635 (open): a missing entry freshness contract costs a second model call.
  - #746 (open): the fact-extraction request and the ignored per-agent switch. `docs/turn-budgets.md` on `dev` now documents the request and the top-level switch.
  - #516 (closed): reconcile turn usage statistics with actual provider calls. Point 1 above is consistent with that work.
  - #497 (closed): assess per-stage context and tool-schema token cost.
  - #1273 (open): the 0.1.27 system prompt names `respond` and `clarify` tools that a request does not offer. Not measured here.
- Not verified: dev `e0aa4b8d` or any commit other than the 0.1.27 wheel; any live model; tool-using turns; whether a success-memory reflection request can be sent after `Agent.run` has returned and the agent has closed, which this harness would not see for its last row.
- Before posting, re-read the thread. It moves, and the maintainer set a seven-day revisit on the evidence request.
