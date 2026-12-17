## Summary

`web.fetch` (core-http backend) takes the charset only from the `Content-Type` header. When the header has no charset, it decodes the body as UTF-8 with `errors="replace"`. It never reads `<meta charset>` or `<meta http-equiv="Content-Type">`, and it has no fallback when the bytes are not valid UTF-8.

On pages served in windows-1252 or ISO-8859-1 without a header charset, every non-ASCII character becomes U+FFFD before the model sees the text. The replacement is lossy, so the stored `extracted_text` artifact is corrupted as well.

Brazil's federal legislation site does exactly this: `www.planalto.gov.br` sends `Content-Type: text/html` with no charset, and the pages are windows-1252.

## Environment

- openminion 0.1.27 from PyPI, CPython 3.12.14, macOS 26.5
- Same code on `dev` at `fb0095b2c3`: `src/openminion/tools/fetch/providers/core_http.py`, `_decode_body` (line 97), called at line 329
- No provider call is needed for the repro

## Repro 1: offline, no network, no API key

```python
from openminion.tools.fetch.providers import core_http

text = "Presidência da República. Art. 1º A locação de imóvel urbano (Redação dada pela Lei nº 12.112)"
legacy = text.encode("windows-1252")

cases = {
    "no charset anywhere": ("text/html", b"<html><head><title>L</title></head><body>" + legacy + b"</body></html>"),
    "<meta charset>": ("text/html", b'<html><head><meta charset="windows-1252"></head><body>' + legacy + b"</body></html>"),
    "<meta http-equiv>": ("text/html", b'<html><head><meta http-equiv="Content-Type" content="text/html; charset=iso-8859-1"></head><body>' + legacy + b"</body></html>"),
    "header charset (control)": ("text/html; charset=windows-1252", legacy),
}
for name, (ctype, body) in cases.items():
    decoded = core_http._decode_body(ctype, body)
    print(name, decoded.count("�"), core_http._extract_html_text(decoded)[:40])
```

Actual output on 0.1.27:

```
no charset anywhere 9 L Presid�ncia da Rep�blica. Art. 1� A
<meta charset> 9 Presid�ncia da Rep�blica. Art. 1� A loca
<meta http-equiv> 9 Presid�ncia da Rep�blica. Art. 1� A loca
header charset (control) 0 Presidência da República. Art. 1º A loca
```

Only the header-labeled control decodes correctly. The two documents that declare their encoding in HTML still lose every accented character.

## Repro 2: live page through the tool

```bash
openminion tools run web.fetch --runtime-source inproc \
  --json '{"url":"https://www.planalto.gov.br/ccivil_03/leis/l8245.htm"}'
```

Response (trimmed): `status_code: 200`, `content_type: "text/html"`, `content_bytes: 108750`, and

```
"content": "L8245 Presid�ncia da Rep�blica Casa Civil Subchefia para Assuntos Jur�dicos ...
Art. 1� A loca��o de im�vel urbano regula - se pelo disposto nesta lei ..."
```

`curl` on the same URL confirms the bytes: `0xEA` for `ê` at offset 503, which is invalid UTF-8 and valid windows-1252.

## Expected

Follow the HTML encoding sniffing order used by browsers:

1. BOM
2. charset from the `Content-Type` header (current behavior)
3. a `<meta charset>` or `<meta http-equiv="Content-Type">` prescan of the first 1024 bytes
4. if no label is found and strict UTF-8 decoding fails, fall back to windows-1252

Step 4 is the WHATWG default for unlabeled legacy documents. It never changes a document that is valid UTF-8.

## Impact

- A model reading Portuguese, Spanish, French or German legal or government pages through `web.fetch` cannot quote an accented word. Phrases like "Redação dada pela Lei" never match.
- An agent that hashes or diffs `extracted_text` stores corrupted text, and the original cannot be recovered from the artifact.
- The failure is silent: `ok: true`, `status_code: 200`, no warning.

In our corpus, all 104 distinct `planalto.gov.br` law URLs behave this way.

## Search before filing

I found no open or closed issue or PR that mentions charset, encoding sniffing, `_decode_body`, windows-1252, ISO-8859 or U+FFFD in `tools/fetch`. The closest is #940 (Windows console encoding in the CLI), which is unrelated.

## Fix

I can send a small PR in `core_http.py`: a `_sniff_html_charset()` helper for the BOM and the meta prescan, a strict-UTF-8-then-windows-1252 fallback inside `_decode_body`, and unit tests for the four cases above. It needs no new dependency. I'll wait for confirmation that this is in scope before opening it.

Found while building an agent for Cortensor Hackathon #5 that checks Brazilian law citations against the official text.
