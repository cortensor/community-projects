# U7: draft comment for openminion/openminion issue #853

**Duplicate. Do not open a new issue.** This is already reported as #853, "`Agent(output_type=Model)` does not tell the model the schema, so replies fail validation" (open since 2026-11-22; labels `bug`, `area:sdk`, `status:maintainer-investigation`). A maintainer has confirmed the source-level fact there.

Status: drafted, not filed. Type: question, as a comment on #853.
The comment text is everything between the two rules. The notes after the second rule are ours and stay here.

What #853 already holds, so the comment does not repeat it:

- The maintainer confirmed from source that `output_type` is used only by `Agent._coerce_output` after the turn and that `_build_payload` carries no schema, and captured a payload at the fake-runtime boundary.
- Another reporter captured provider request bodies in-process on 0.1.23 with live requests and found no schema.
- The original reporter re-checked 0.1.25 and holds the proposal for automatic schema delivery. The maintainer put implementation on hold, asked for a bounded proposal that includes "an actual outbound model-request assertion", and said a small documentation correction is acceptable. No new paid runs are requested.

What the comment adds: a re-check on the released 0.1.27 wheel, an offline wire-level control that needs no provider account, and one question about the documentation sentence.

**Comment for:** #853

---

Re-checked on openminion 0.1.27 from PyPI (Python 3.12.16, macOS 26.2 arm64). `api/agent.py` on `dev` at `fb0095b2` is byte-identical to that wheel, so the finding stands there too.

In case it is useful as the outbound-request control asked for above, here is one that runs offline with no provider account. It points an isolated `OPENMINION_HOME` at a local OpenAI-compatible endpoint, runs one `Agent(output_type=Out).run(...)` turn through the public API, and searches the raw body of every provider request. The field name `zzfield` is chosen so it cannot appear by accident.

```python
# Agent(output_type=Model) sends no schema to the model; the reply is only validated afterwards.
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from openminion import Agent, AgentOutputValidationError
from pydantic import BaseModel

seen = []  # raw bodies of every model request


class Out(BaseModel):
    zzfield: str


class StubModel(BaseHTTPRequestHandler):  # offline OpenAI-compatible endpoint; always says "hello"
    def do_POST(self):
        seen.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.wfile.write(b'HTTP/1.0 200 OK\r\n\r\n{"choices": [{"message": {"content": "hello"}}]}')


stub = HTTPServer(("127.0.0.1", 0), StubModel)
threading.Thread(target=stub.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as home:  # isolated OPENMINION_HOME pointed at the stub
    os.environ.update(OPENMINION_HOME=home, OPENAI_COMPATIBLE_API_KEY="offline")
    cli = [sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible"]
    cli += ["--model", "stub", "--no-chat", "--base-url", f"http://127.0.0.1:{stub.server_port}/v1"]
    subprocess.run(cli, capture_output=True, check=True)
    try:
        with Agent(instructions="Be brief.", output_type=Out) as agent:
            agent.run("say hi")
    except AgentOutputValidationError as exc:
        print("raised:", str(exc).splitlines()[0])
    for needle in ("Be brief.", "response_format", "json_schema", "zzfield"):
        print(f"requests containing {needle!r}: {sum(needle in r for r in seen)} of {len(seen)}")
```

Output:

```
raised: Reply did not validate against Out: 1 validation error for Out
requests containing 'Be brief.': 1 of 3
requests containing 'response_format': 0 of 3
requests containing 'json_schema': 0 of 3
requests containing 'zzfield': 0 of 3
```

The turn made three provider requests. The `instructions` text is in one of them. None carries the field name, a `json_schema`, or a `response_format` parameter, so on the `custom-openai-compatible` provider the schema is delivered neither in a prompt nor as a provider structured-output parameter. This is a payload fact only; it says nothing about how often a live model answers in the wrong shape.

One question on the documentation correction mentioned above. I could not find the behavior stated anywhere: the `Agent` docstring does not mention it, `API_COMPATIBILITY.md` says "Structured Pydantic output should be exact JSON", and `examples/sdk/structured_output.py` works because it restates the shape in `instructions`. #993 (Refs #933) adds what happens when validation fails but, as far as I can see in its diff, not that the schema is never sent. Would a one-sentence addition next to that paragraph be accepted as a separate docs-only change, or should it ride on #993? Suggested wording:

> `output_type` validates and coerces the final reply only. Its schema is not sent to the model, so state the expected JSON shape in `instructions` or in the message.

I am not proposing a schema-delivery design here; that stays with the original reporter's proposal.

---

## Our notes (not part of the comment)

- Tracked by: `tests/integration/test_stub_agent.py::test_output_type_schema_is_never_sent_to_the_model`.
- Repro file: `docs/upstream/repro/u7_output_type_schema_not_sent.py`. Run from the project root with `uv run python docs/upstream/repro/u7_output_type_schema_not_sent.py`. The script above is that file, byte for byte. It uses a temp `OPENMINION_HOME`; `~/.openminion` did not exist before or after the runs.
- The task described U7 as a new "question plus proposal". It is not new, so this draft is a comment. Whether to post it at all is a judgment call: it adds a version re-check, a self-contained control and a docs question, and no new finding. Posting nothing is a reasonable choice.
- Is the behavior documented as intended? No. See the comment's last paragraph for where I looked. The upstream files were read from `dev` on 2026-12-18.
- Why three requests: the stub answers every request with the plain text `hello`, so the turn is one entry request, one `freshness_classify` request and its schema-repair retry. See `docs/upstream/issue-777-evidence.md` for that breakdown.
- Related upstream items. Each was open when checked on 2026-12-18:
  - #853: the existing report of this.
  - #1024: schema not propagated to Ollama's `format` when custom tools are attached. Same root, provider-specific, labelled enhancement.
  - #933 and PR #993: docs for `AgentOutputValidationError` and tool side effects.
  - #567: the `openminion: ` reply prefix breaks `output_type`. The maintainer asked in #853 to keep it separate, along with #770 and #852 (failure handling before coercion).
  - #720 and #726: a later runtime step rewrites a valid answer. Cited by a commenter in #853.
  - #1022: the same reply prefix, cited in #1024.
  - #1214, #1170, #1171, #884 and PR #1169: other `output_type` and JSON-reply reports found by the search. None is this bug.
- Duplicate search, 2026-12-18, read-only `gh search issues --include-prs` on `openminion/openminion`, open and closed. "output_type schema": #853, #1024, #1214, #1169, #884, #1171, #1170.
- Not verified: any provider other than `custom-openai-compatible`, and any live model.
