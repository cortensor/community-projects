"""F11 live repro: a paused WRITE_SAFE call answered in Portuguese. Usage: python i18n_confirm.py sim[,yes,...]"""
import json, os, sys, tempfile, time
from openminion import Agent, tool

REPLIES = sys.argv[1].split(","); REPLY = sys.argv[1]; MODEL = None
WRITES = []

@tool(min_scope="WRITE_SAFE", idempotent=False)
def save_note(path: str, content: str) -> str:
    """Write a note file to disk."""
    WRITES.append(path)
    with open(path, "w", encoding="utf-8") as f: f.write(content)
    return f"wrote {path}"

def dump(r):
    md = dict(r.metadata or {})
    return {"text": r.text, "thread_id": getattr(r, "thread_id", None),
            "meta": {k: md.get(k) for k in ["llm_calls_count", "tool_calls_count", "respond_kind", "tool_loop_termination_reason"]}}

tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "nota.txt"); out = {"reply": REPLY}; t0 = time.time()
with Agent(model=MODEL, instructions="Use save_note to save exactly what is asked. Answer in the user's language.", tools=[save_note], session_id=f"i18n-{int(t0)}") as a:
    r1 = a.run(f"Salve uma nota em {p} com o conteúdo: Art. 1º revogado", timeout_seconds=180)
    out["r1"] = dump(r1); out["exists_after_pause"] = os.path.exists(p)
    for n, reply in enumerate(REPLIES, 2):
        rn = a.run(reply, thread_id=r1.thread_id, timeout_seconds=180)
        out[f"r{n}"] = dump(rn) | {"sent": reply, "file_exists": os.path.exists(p)}
    out["exists_after_reply"] = os.path.exists(p); out["writes"] = len(WRITES)
out["elapsed_s"] = round(time.time() - t0, 1)
print(json.dumps(out, ensure_ascii=False, indent=1))
