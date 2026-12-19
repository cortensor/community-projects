"""The smallest Outlast job: one OpenMinion agent turn, then one write that happens exactly once.

    uv run python -m examples.quickstart "Pen 3 lost 12 birds overnight and we called the vet."

It needs a provider set up for OpenMinion (`openminion setup`), like any Agent. The job's
key is made from the text, so the same command is the same job: stop it half way and run
it again, and the turn that already answered is not run again and the line is saved once.
"""

from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

from openminion import Agent

from outlast.store import JobStore
from outlast.worker import Worker
from outlast.workflow import Registry, step, workflow

registry = Registry()


@workflow("note.summarise", registry=registry)
class Summarise:
    @step(kind="model")  # tried again after a failure, with backoff, up to 60 times
    def draft(ctx):
        turn = ctx.agent_turn(
            # Outlast builds the OpenMinion runtime, one at a time, and passes it in.
            lambda runtime: Agent(instructions="Summarise the note in one short line.", runtime=runtime),
            ctx.input["text"],
            timeout_seconds=900,
        )
        return {"line": turn.text.removeprefix("openminion: ").strip()}

    @step  # starts from the saved draft: a crash here never repeats the model turn
    def save(ctx):
        line = ctx.outputs["draft"]["line"]
        ctx.effect(  # applied exactly once: the row and its receipt commit together
            f"save:{ctx.job_key}",
            lambda conn: conn.execute("INSERT INTO notes VALUES (?, ?)", (ctx.job_key, line)),
        )
        return {"line": line}


def main(text: str, *, path: str | Path = "quickstart.db", key: str | None = None) -> dict:
    store = JobStore(path)
    store.connection().execute("CREATE TABLE IF NOT EXISTS notes (job_key TEXT PRIMARY KEY, line TEXT)")
    worker = Worker(store, registry)
    worker.start()
    key = key or f"note-{hashlib.sha256(text.encode()).hexdigest()[:12]}"
    store.accept(key, "me", "note.summarise", {"text": text})  # durable from this line on
    worker.wake()
    while (job := store.get(key)).state not in ("DONE", "DEAD", "REJECTED"):
        time.sleep(0.2)
    worker.stop()
    store.close()
    return {"state": job.state, "result": job.result, "error": job.error}


if __name__ == "__main__":
    print(main(" ".join(sys.argv[1:]) or "Pen 3 lost 12 birds overnight and we called the vet."))
