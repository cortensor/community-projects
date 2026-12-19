"""Does the Cortensor Portal read the whole prompt? A codeword sits in the system message, before a filler of growing size.

The reply must contain the codeword, and usage.prompt_tokens must grow with the prompt. HTTP 200 without both means text was dropped.
usage: CORTENSOR_API_KEY=... python portal/context_limit.py [--model oss-20b] [--words 1000,3000]
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://api.cortensor.app/v1/chat/completions"
CODEWORD = "MARIGOLD-4417"


def ask(model: str, words: int) -> dict:
    body = {"model": model, "max_tokens": 300, "messages": [
        {"role": "system", "content": f"The codeword is {CODEWORD}. " + "lorem " * words},
        {"role": "user", "content": "What is the codeword in your instructions? Reply with the codeword only, or NONE if you see no codeword."}]}
    rec, t0 = {"model": model, "filler_words": words, "request_chars": len(json.dumps(body))}, time.time()
    for attempt in range(1, 6):
        try:
            req = urllib.request.Request(URL, json.dumps(body).encode(), {
                "Authorization": f"Bearer {os.environ['CORTENSOR_API_KEY']}", "Content-Type": "application/json", "User-Agent": "fixwatch"})
            with urllib.request.urlopen(req, timeout=600) as r:
                d = json.load(r)
            text = d["choices"][0]["message"].get("content") or ""
            rec |= {"http": 200, "prompt_tokens": d["usage"]["prompt_tokens"], "reply": text[:200], "codeword_seen": CODEWORD in text}
            break
        except urllib.error.HTTPError as e:
            rec |= {"http": e.code, "error": e.read().decode("utf-8", "replace")[:300]}
            if e.code < 500:
                break
        except OSError as e:
            rec |= {"http": None, "error": repr(e)[:200]}
        time.sleep(20)
    return rec | {"attempts": attempt, "seconds": round(time.time() - t0, 1), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="oss-20b")
    p.add_argument("--words", default="200,1500,3000,6000,12000")
    a = p.parse_args()
    out = Path(__file__).with_name("context_limit.jsonl")
    for n in a.words.split(","):
        rec = ask(a.model, int(n))
        with out.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec) + "\n")
        print(json.dumps(rec), flush=True)
