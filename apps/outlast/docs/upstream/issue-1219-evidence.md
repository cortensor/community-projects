# Evidence note: draft comment for openminion/openminion issue #1219

Status: drafted, not filed. Type: comment on an existing issue.
The comment text is everything between the two rules. The notes after the second rule are ours and stay here.

#1219 is the right place. Its title is "[0.1.26] A text reply holding only the `respond` arguments reaches the user as raw JSON"; it is open, labelled `question`, `area:providers`, `status:maintainer-investigation`.

What the thread already holds, so the comment does not repeat it:

- A reproduction at the parser boundary: `{"tool_calls": [...]}` is read as a `respond` call, the bare arguments `{"answer": ..., "freshness": ...}` are not, and are not detected as a raw tool payload either.
- Live: Cerebras `gpt-oss-120b`, 48 answer turns, three replies with only the arguments, all three returned to the user as raw JSON.
- The maintainer verified the parser result on dev `7a9872b8` and declined detection by key matching: bare arguments do not identify a tool call, and a JSON answer the user asked for could carry the same keys. A bounded proposal against the owner of #1141 was asked for. The brain and core are on hold.

What the comment adds: a second model and network where this shape is the usual reply and not the rare one; a control through the public `Agent.run` that also shows the second request the turn then pays for; and what the shape does to `output_type`, including one case that validates and returns an empty value. It proposes nothing for the brain.

**Comment for:** #1219

---

Adding a second model and network, and what this shape does one level up in `Agent.run`. There is no proposal for the brain in this comment.

**Live.** openminion 0.1.27 from PyPI, Python 3.12, macOS, config from `openminion setup --provider cortensor-portal --model oss-20b --no-chat`, a plain `Agent` with no tools of its own, Cortensor Portal on 2026-12-18. The turn asked for a short plan as one JSON object. Of six replies to that turn that we kept word for word, five were the bare `respond` arguments as content, with `freshness` as a string:

```
{"answer":"{\"title\":\"...\",\"sections\":[...]}","freshness":"local_only"}
```

The sixth was one stray sentence. That is six replies of one kind of turn in two runs, so it says the shape is common for this model on this network, not how common. Replies to turns that asked for prose came back as prose. The seven replies are in our repository as a test fixture: https://github.com/martinvibes/outlast/blob/main/tests/examples/portal_replies.json

**Through `Agent.run`, offline.** A scripted OpenAI-compatible endpoint answers the same turn twice: once with a `respond` call and once with that call's arguments as content. No key is needed; the script and its output are at the end.

| `output_type` | Answer given through a `respond` call | The same answer, arguments written as content |
| --- | --- | --- |
| none | `result.text` is the answer; 1 request | `result.text` is the whole object; 2 requests |
| `Word` (`word: str`), answer `{"word": "hi"}` | `Word(word='hi')` | `AgentOutputValidationError`; `raw_text` is the whole object |
| `Report` (`events: list[str] = []`), answer `{"events": ["3 birds died"]}` | `Report(events=['3 birds died'])` | `Report(events=[])`, with no error |

Three things in it that I did not find in this thread or in #1168:

1. **The turn pays for a second request.** Because no `respond` call arrived, the freshness classification request of #635 is sent as well. On the Portal that request failed every time for us (10 of 10, HTTP 502 `Model tool arguments do not match the advertised schema`, 45 to 75 seconds each), so a turn that replied in this shape cost two requests of the plan's allowance, and the second bought nothing.
2. **With `output_type`, the envelope is what gets validated.** #1168 reports the `{"tool_calls": [...]}` form. The bare form fails the same way when the type has a required field.
3. **When every field of the type has a default, the bare envelope validates.** `_coerce_output` hands the object to `model_validate_json`; pydantic ignores the unknown keys `answer` and `freshness`; the result is a valid, empty value, and what the model reported is gone without an error. Our farm reader returned "no events in this report" for a report that had been read correctly. A type with `extra="forbid"` or one required field turns this into the error of point 2.

**What we did downstream**, in case it is useful as a data point for the bounded proposal: the application opens the envelope itself: an object that has `answer` and no key other than `answer` and `freshness`. That is the key matching declined above for the brain; it is safe where it sits because this application never asks a model for an object with those keys. It is not a suggestion for the SDK.

A documentation note may be in scope even under the hold: next to `output_type`, say that a type whose fields all have defaults can validate a reply that is not the answer, and that `extra="forbid"` or a required field avoids it.

**Not claimed.** Nothing about how often other models reply this way. The live sample is six replies. The offline control shows what OpenMinion does with the shape, not that a model produces it.

<details>
<summary>Script and raw output</summary>

```python
# A model that writes the arguments of the `respond` tool as its reply gets the whole object back as the answer.
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from openminion import Agent, AgentOutputValidationError
from pydantic import BaseModel

FRESHNESS = {"domain": "general", "time_sensitive": False, "needs_live_data": False, "needs_sources": False,
             "needs_exact_date": False, "answer_mode": "local_only", "confidence": 0.9}
mode = {"as_text": True, "answer": ""}
kinds = []  # which request each one was, in order


class Word(BaseModel):
    word: str


class Report(BaseModel):
    events: list[str] = []


class StubModel(BaseHTTPRequestHandler):  # offline OpenAI-compatible endpoint
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        entry = body.get("tool_choice") == "auto"  # the answer request; the other is the forced freshness call
        kinds.append("answer" if entry else "freshness follow-up")
        if entry and mode["as_text"]:
            message = {"role": "assistant", "content": json.dumps({"answer": mode["answer"], "freshness": "local_only"})}
        else:
            name = "respond" if entry else body["tool_choice"]["function"]["name"]
            arguments = {"answer": mode["answer"], "freshness": FRESHNESS} if entry else FRESHNESS
            call = {"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
            message = {"role": "assistant", "content": None, "tool_calls": [call]}
        reply = json.dumps({"choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}).encode()
        self.wfile.write(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n" + reply)


def turn(answer, as_text, output_type=None):
    mode.update(as_text=as_text, answer=answer)
    kinds.clear()
    how = "written as text  " if as_text else "as a respond call"
    try:
        with Agent(instructions="Be brief.", output_type=output_type) as agent:
            result = agent.run("say hi")
        got = repr(result.text) if output_type is None else f"output={result.output!r}"
    except AgentOutputValidationError as exc:
        got = f"AgentOutputValidationError, raw_text={exc.raw_text!r}"
    print(f"  {how} -> {got}\n  {' ' * len(how)}    requests: {', '.join(kinds)}")


stub = HTTPServer(("127.0.0.1", 0), StubModel)
threading.Thread(target=stub.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as home:  # isolated OPENMINION_HOME pointed at the stub
    os.environ.update(OPENMINION_HOME=home, OPENAI_COMPATIBLE_API_KEY="offline")
    cli = [sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible"]
    cli += ["--model", "stub", "--no-chat", "--base-url", f"http://127.0.0.1:{stub.server_port}/v1"]
    subprocess.run(cli, capture_output=True, check=True)
    print("1. no output_type; the answer is 'The hens are fine.'")
    turn("The hens are fine.", as_text=False)
    turn("The hens are fine.", as_text=True)
    print("2. output_type=Word (word: str); the answer is the JSON {\"word\": \"hi\"}")
    turn('{"word": "hi"}', as_text=False, output_type=Word)
    turn('{"word": "hi"}', as_text=True, output_type=Word)
    print("3. output_type=Report (events: list[str] = []); the answer is the JSON {\"events\": [\"3 birds died\"]}")
    turn('{"events": ["3 birds died"]}', as_text=False, output_type=Report)
    turn('{"events": ["3 birds died"]}', as_text=True, output_type=Report)
```

```
1. no output_type; the answer is 'The hens are fine.'
  as a respond call -> 'openminion: The hens are fine.'
                       requests: answer
  written as text   -> 'openminion: {"answer": "The hens are fine.", "freshness": "local_only"}'
                       requests: answer, freshness follow-up
2. output_type=Word (word: str); the answer is the JSON {"word": "hi"}
  as a respond call -> output=Word(word='hi')
                       requests: answer
  written as text   -> AgentOutputValidationError, raw_text='openminion: {"answer": "{\\"word\\": \\"hi\\"}", "freshness": "local_only"}'
                       requests: answer, freshness follow-up
3. output_type=Report (events: list[str] = []); the answer is the JSON {"events": ["3 birds died"]}
  as a respond call -> output=Report(events=['3 birds died'])
                       requests: answer
  written as text   -> output=Report(events=[])
                       requests: answer, freshness follow-up
```

</details>

---

## Our notes (not part of the comment)

- Tracked by: `tests/canaries/test_answer_envelope.py` (three tests, each with the `respond` call as its control).
- Repro file: `docs/upstream/repro/issue1219_respond_arguments_as_text.py`, output in `docs/upstream/repro/issue1219-output.txt`. Run from the project root with `uv run python docs/upstream/repro/issue1219_respond_arguments_as_text.py`. The script above is that file, byte for byte.
- Found by reading what the pilot run stored, not by a test: [docs/results/live-portal.md](../results/live-portal.md).
- Duplicate search, 2026-12-19, read-only `gh search issues --include-prs` on `openminion/openminion`: #1219 (this shape, untyped), #1168 (the `tool_calls` form against `output_type`), #738 (a pull request that scans every JSON object in `_coerce_output`), #1141 (Gemma 4's text form of the call), #635 (the second request), #718 (the classification request refused by Groq for its arguments), #1277 (an opt-out for the classification request, withdrawn). All open when checked. So this is not filed as a new issue.
- The link to `portal_replies.json` points at `main`. Check that the file is on `main` before posting.
- Not verified: `gemma4` on the Portal; any provider other than the Portal for the live part.
