"""F05: web.fetch (core-http) decodes legacy-encoded HTML as UTF-8 and destroys every accented character.

No network, no API key. Runs against the installed openminion package.
"""
import openminion
from openminion.tools.fetch.providers import core_http

text = "Presidência da República. Art. 1º A locação de imóvel urbano (Redação dada pela Lei nº 12.112)"
legacy = text.encode("windows-1252")

cases = {
    "no charset anywhere (planalto.gov.br today)": ("text/html", b"<html><head><title>L</title></head><body>" + legacy + b"</body></html>"),
    "<meta charset=windows-1252> in the document": ("text/html", b'<html><head><meta charset="windows-1252"></head><body>' + legacy + b"</body></html>"),
    "<meta http-equiv content=...charset=iso-8859-1>": ("text/html", b'<html><head><meta http-equiv="Content-Type" content="text/html; charset=iso-8859-1"></head><body>' + legacy + b"</body></html>"),
    "charset in the Content-Type header (control)": ("text/html; charset=windows-1252", legacy),
}
print("openminion", openminion.OPENMINION_VERSION)
for name, (ctype, body) in cases.items():
    decoded = core_http._decode_body(ctype, body)
    ok = "Presidência" in decoded and "�" not in decoded
    print(f"[{'OK ' if ok else 'BAD'}] {name}: replacement chars={decoded.count(chr(0xFFFD))} -> {core_http._extract_html_text(decoded)[:60]!r}")
