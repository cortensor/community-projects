"""Keyword search over the bundled Markdown docs corpus.

Pure functions only: no model, no network, no OpenMinion import, so this
module is unit-testable offline.
"""

from __future__ import annotations

import re
from pathlib import Path

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "for", "and", "or", "with", "by", "at", "from",
    "as", "it", "its", "this", "that", "these", "those", "i", "you", "we",
    "how", "what", "when", "where", "which", "can", "do", "does", "did",
    "my", "your", "our", "not", "no", "if", "then", "than", "so", "but",
    "use", "used", "using", "one", "two", "also", "into", "over", "per",
}

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _stem(token: str) -> str:
    """Tiny suffix stemmer so 'installation' matches 'install'.

    Only strips a suffix when the remaining stem is still meaningful.
    """
    for suffix in ("ation", "ing", "ed", "es"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            return token[: -len(suffix)]
    if token.endswith("s") and len(token) > 3:
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    """Lowercase stemmed word tokens, dropping stopwords and short tokens."""
    return [
        _stem(tok) for tok in _TOKEN_RE.findall(text.lower())
        if tok not in STOPWORDS and len(tok) > 1
    ]


def load_docs(docs_dir: str | Path) -> list[dict]:
    """Load every ``*.md`` file under *docs_dir*.

    Returns a list of ``{"path", "title", "text"}`` dicts, sorted by path.
    ``path`` is the file name relative to *docs_dir*; ``title`` is the first
    ``# `` heading, falling back to the file stem.
    """
    root = Path(docs_dir)
    docs = []
    for path in sorted(root.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = path.stem
        for line in text.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        docs.append({"path": path.name, "title": title, "text": text})
    return docs


def _best_snippet(text: str, query_tokens: set[str], max_chars: int = 600) -> str:
    """Return the paragraph that best matches the query tokens."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    best_para, best_score = "", -1
    for para in paragraphs:
        flat = " ".join(para.split())
        tokens = set(tokenize(flat))
        score = len(tokens & query_tokens)
        # Prefer short, on-point paragraphs over long ones.
        if score > best_score:
            best_para, best_score = flat, score
    if best_score <= 0:
        return ""
    return best_para[:max_chars]


def search(query: str, docs: list[dict], top_k: int = 5) -> list[dict]:
    """Rank docs by query-token overlap.

    Title matches count double. Returns up to *top_k* entries shaped as
    ``{"path", "title", "score", "snippet"}`` with a positive score only.
    """
    query_tokens = set(tokenize(query))
    if not query_tokens:
        return []
    ranked = []
    for doc in docs:
        title_tokens = set(tokenize(doc["title"]))
        body_tokens = set(tokenize(doc["text"]))
        score = 2 * len(title_tokens & query_tokens) + len(body_tokens & query_tokens)
        if score <= 0:
            continue
        ranked.append({
            "path": doc["path"],
            "title": doc["title"],
            "score": score,
            "snippet": _best_snippet(doc["text"], query_tokens),
        })
    ranked.sort(key=lambda item: (-item["score"], item["path"]))
    return ranked[:top_k]


def read_doc(docs_dir: str | Path, rel_path: str) -> str:
    """Read one doc file by name relative to *docs_dir*.

    Raises ``ValueError`` for paths that escape the docs directory or are not
    Markdown files, and ``FileNotFoundError`` for missing files.
    """
    root = Path(docs_dir).resolve()
    target = (root / rel_path).resolve()
    if not str(target).startswith(str(root) + "/") and target != root:
        raise ValueError(f"path escapes docs directory: {rel_path!r}")
    if target.suffix.lower() != ".md":
        raise ValueError(f"not a Markdown file: {rel_path!r}")
    return target.read_text(encoding="utf-8")
