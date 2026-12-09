"""Fetch the MinionHelp docs snapshot (OpenMinion + Cortensor docs).

Run once at build time; the snapshot in docs/ is what ships in the repo.
Usage: python scripts/fetch_docs.py
"""
import json, re, sys, time
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0"

OPENMINION = [
    "getting-started/installation/",
    "getting-started/quickstart/",
    "getting-started/quickstart-programmatic/",
    "getting-started/configuration/",
    "getting-started/choose-your-path/",
    "concepts/architecture/",
    "concepts/tool-system/",
    "concepts/turn-lifecycle/",
    "concepts/memory/",
    "concepts/providers/",
    "concepts/runtime-modes/",
    "concepts/workflow-modes/",
    "concepts/execution-flow/",
    "concepts/terminology/",
    "examples/python/tool-using-agent/",
    "examples/python/structured-output/",
    "examples/python/sessions-and-multi-user/",
    "examples/python/handoffs-and-subagents/",
    "examples/python/streaming-and-progress/",
    "examples/providers/cortensor/",
    "examples/providers/openrouter/",
    "examples/patterns/error-handling/",
    "guides/permissions-and-approvals/",
    "guides/sessions-and-history/",
    "guides/operations-and-troubleshooting/",
    "guides/adding-a-tool-plugin/",
    "reference/cli-commands/",
    "reference/environment-variables/",
    "reference/provider-model-matrix/",
    "reference/tool-catalog/",
]
CORTENSOR = [
    "ecosystem/hackathon-5/",
    "ecosystem/hackathon-project-ideas/",
    "overview/what-is-cortensor-today/",
    "overview/architecture-at-a-glance/",
    "concepts/multi-layer-network/",
    "concepts/network-roles/",
    "concepts/private-inference/",
    "concepts/sessions-and-task-queue/",
    "getting-started/pick-your-path/",
    "getting-started/web2-api-reference/",
    "ecosystem/use-cases/",
    "ecosystem/tokenomics/",
]

def fetch(url):
    req = Request(url, headers={"User-Agent": UA})
    with build_opener(ProxyHandler()).open(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def extract_text(html):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    art = soup.find("article") or soup.find("main") or soup.body
    if art is None:
        return ""
    for tag in art.find_all(["script", "style", "nav"]):
        tag.decompose()
    text = art.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text

def slug(prefix, path):
    return prefix + "-" + path.strip("/").replace("/", "-")

def main():
    root = Path(__file__).resolve().parent.parent
    docs_dir = root / "docs"
    docs_dir.mkdir(exist_ok=True)
    manifest = []
    jobs = [("om", "https://www.openminion.com/docs/", p) for p in OPENMINION]
    jobs += [("ct", "https://docs-v2.cortensor.network/", p) for p in CORTENSOR]
    for prefix, base, path in jobs:
        url = base + path
        name = slug(prefix, path)
        try:
            html = fetch(url)
            text = extract_text(html)
            title = text.split("\n", 1)[0][:120] if text else path
            out = docs_dir / (name + ".md")
            out.write_text(f"# {title}\n\nSource: {url}\nFetched: 2026-12-04\n\n{text}\n", encoding="utf-8")
            manifest.append({"id": name, "source": prefix, "url": url, "title": title, "chars": len(text)})
            print(f"OK {name} ({len(text)} chars)")
        except Exception as e:
            print(f"FAIL {url}: {e}", file=sys.stderr)
        time.sleep(0.3)
    (docs_dir / "index.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"snapshot: {len(manifest)} pages")

if __name__ == "__main__":
    main()
