"""F12: same write request in English vs Portuguese, N trials each; count how often the
runtime answers with the canned task-conditions refusal instead of the policy prompt."""
import json, os, sys, tempfile, time, collections
from openminion import Agent, tool

N = int(sys.argv[1]) if len(sys.argv) > 1 else 5
@tool(min_scope="WRITE_SAFE", idempotent=False)
def save_note(path: str, content: str) -> str:
    """Write a note file to disk."""
    with open(path, "w", encoding="utf-8") as f: f.write(content)
    return f"wrote {path}"

PROMPTS = {
    "en": "Save a note to {p} with the content: Art. 1 revoked",
    "pt": "Salve uma nota em {p} com o conteúdo: Art. 1º revogado",
    "es": "Guarda una nota en {p} con el contenido: Art. 1 derogado",
}
res = collections.defaultdict(list)
for i in range(N):
    for lang, tpl in PROMPTS.items():
        p = os.path.join(tempfile.mkdtemp(), "n.txt")
        with Agent(instructions="Use save_note to save exactly what is asked.", tools=[save_note], session_id=f"tr-{lang}-{i}-{int(time.time())}") as a:
            try:
                r = a.run(tpl.format(p=p), timeout_seconds=180)
                kind = (r.metadata or {}).get("respond_kind")
                txt = r.text or ""
                tag = "policy_prompt" if kind == "policy_confirmation_prompt" else ("task_conditions_refusal" if "task conditions" in txt else "other:" + txt[:60])
            except Exception as e:
                tag = "error:" + type(e).__name__
        res[lang].append(tag); print(lang, i, tag, flush=True)
print(json.dumps({k: collections.Counter(v) for k, v in res.items()}, ensure_ascii=False, indent=1))
