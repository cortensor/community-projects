"""Original-offset span locator for grounded quotes. Zero OpenMinion imports."""

from __future__ import annotations

import unicodedata

QUOTE_TRANSLATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00a0": " ",
    }
)


def normalize_with_map(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Normalize text for matching while mapping each output char to original (start, end)."""
    raw_norm: list[str] = []
    raw_spans: list[tuple[int, int]] = []
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if ch == "\r":
            end = i + 2 if (i + 1 < n and text[i + 1] == "\n") else i + 1
            raw_norm.append(" ")
            raw_spans.append((i, end))
            i = end
            continue
        if ch in {"\n", "\t", " "} or ch == "\u00a0":
            raw_norm.append(" ")
            raw_spans.append((i, i + 1))
            i += 1
            continue
        if unicodedata.category(ch) == "Cf":
            i += 1
            continue

        # Collect base char + combining marks, stripping interleaved Cf chars
        start = i
        cluster_chars = [ch]
        i += 1
        while i < n:
            nxt = text[i]
            cat = unicodedata.category(nxt)
            if cat == "Cf":
                i += 1
                continue
            if cat.startswith("M"):
                cluster_chars.append(nxt)
                i += 1
                continue
            break
        end = i

        folded = (
            unicodedata.normalize("NFC", "".join(cluster_chars))
            .translate(QUOTE_TRANSLATION)
            .casefold()
        )
        for out_ch in folded:
            if out_ch.isspace():
                raw_norm.append(" ")
            else:
                raw_norm.append(out_ch)
            raw_spans.append((start, end))

    # Collapse whitespace runs and trim leading/trailing spaces cleanly
    out_chars: list[str] = []
    out_spans: list[tuple[int, int]] = []
    idx = 0
    m = len(raw_norm)
    while idx < m:
        if raw_norm[idx] == " ":
            ws_start = raw_spans[idx][0]
            while idx + 1 < m and raw_norm[idx + 1] == " ":
                idx += 1
            ws_end = raw_spans[idx][1]
            if out_chars:
                out_chars.append(" ")
                out_spans.append((ws_start, ws_end))
        else:
            out_chars.append(raw_norm[idx])
            out_spans.append(raw_spans[idx])
        idx += 1

    if out_chars and out_chars[-1] == " ":
        out_chars.pop()
        out_spans.pop()

    return "".join(out_chars), out_spans


def locate_quote_span(quote: str, text: str) -> tuple[int, int] | None:
    """Locate normalized non-empty quote inside text and return original (start, end) offsets."""
    norm_quote, _ = normalize_with_map(quote)
    if not norm_quote:
        return None
    norm_text, spans = normalize_with_map(text)
    pos = norm_text.find(norm_quote)
    if pos == -1:
        return None
    end_idx = pos + len(norm_quote) - 1
    return spans[pos][0], spans[end_idx][1]


def enclosing_line(text: str, span: tuple[int, int]) -> str:
    """Return the full line (or multi-line block for wrapped quote) containing span."""
    start, end = span
    line_start = text.rfind("\n", 0, max(0, start))
    line_start = 0 if line_start == -1 else line_start + 1
    line_end = text.find("\n", max(start, end))
    if line_end == -1:
        line_end = len(text)
    return text[line_start:line_end]
