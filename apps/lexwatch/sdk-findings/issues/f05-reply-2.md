Thanks. Both refinements are below. The implementation will be on `fix/1247-html-meta-charset` in my fork, and I'll open the PR once you approve this scope.

**1. Supported-label policy.** `codecs.lookup` is gone from the HTML path. Admission is a static table in `core_http`: WHATWG label → Python codec, for the encodings in the WHATWG Encoding Standard that the standard library implements with matching semantics:

- UTF-8 and its labels (`utf-8`, `utf8`, `unicode-1-1-utf-8`, …)
- the single-byte encodings: `windows-874`, `windows-1250` to `windows-1258`, `iso-8859-2` to `-8`, `-10`, `-13` to `-16`, `koi8-r`, `koi8-u`, `ibm866`, `macintosh`, `x-mac-cyrillic`
- the multi-byte legacy encodings, with the closest stdlib codec: `gbk` and `gb18030` → `gb18030`, `big5` → `big5hkscs`, `euc-jp`, `iso-2022-jp`, `shift_jis` → `cp932`, `euc-kr` → `cp949`
- the UTF-16 labels, matched exactly: `utf-16be`, `unicodefffe` → BE; `utf-16`, `utf-16le`, `unicode`, `unicodefeff`, `ucs-2`, `csunicode`, `iso-10646-ucs-2` → LE

The WHATWG windows-1252 aliases (`ascii`, `us-ascii`, `iso-8859-1`, `latin1`, `l1`, `cp819`, …) map to windows-1252, as in the table.

Flow for each source (header, then meta): trim ASCII whitespace, lowercase, look the label up in the table. A label that is not in the table is unsupported and the next source applies. That covers `base64_codec`, `rot_13`, `utf-7`, `utf-16-foo`, `replacement` and anything else, with no `codecs.lookup` call and no exception in the HTML path. Only after a label resolves does the meta rule run: a meta result of UTF-16LE/BE becomes UTF-8, as the prescan specifies. A meta `x-user-defined` becomes windows-1252 for the same reason; as a header label it is unsupported and falls through. If neither header nor meta yields a supported label, the HTML branch returns today's `_decode_body(content_type, payload)`, unchanged, with its current `LookupError` handling. So a header label Python decodes today but the table does not list (`cp850`, `cp437`, `utf-7`) keeps today's output instead of regressing to plain UTF-8. Non-HTML branches call `_decode_body` exactly as now. No broad `except`.

One intended behavior change for HTML: a header `iso-8859-1`, `latin1` or `us-ascii` now decodes as windows-1252, per the WHATWG table, so bytes 0x80 to 0x9F become `€`, `‘`, `’`, `“`, `”` and similar instead of C1 controls. Every other header-labeled HTML page decodes as today.

Stated limits: the stdlib codecs used for `gbk`, `big5`, `shift_jis` and `euc-kr` are close supersets, not byte-for-byte WHATWG decoders, and `iso-8859-8-i` is decoded as `iso-8859-8`. The table is the full admission set; anything else falls through.

**2. Bounded meta prescan.** I'll replace the regex with a small scanner over `payload[:1024]` that follows the steps of the HTML prescan, limited to what decides the encoding:

- `<!--` skips to the next `-->`. A declaration inside a comment never selects an encoding. If the comment does not close inside the window, the scan stops with no result.
- `<meta` followed by whitespace or `/` reads attributes with the "get an attribute" rules (quoted and unquoted values). Duplicate attributes: the first wins and later ones are ignored. `charset` wins as soon as it resolves; `http-equiv="content-type"` plus `content` runs the "extract a character encoding from a meta element" step. The first `<meta>` that yields a supported label ends the scan.
- Any other `<` followed by a letter (`<div`, `<a`, …) has its attributes read the same way and thrown away. So `<div title="<meta charset=windows-1252>">` is consumed as an attribute value and selects nothing.
- `<!`, `</` (with no letter after it) and `<?` skip to the next `>`.
- A tag or attribute cut by the 1,024-byte boundary selects nothing. A declaration has to be complete inside the window to count.

Limits I'll state in the docstring: no XML declaration sniffing, no "tentative vs. certain" confidence, no change-the-encoding reparse, no frequency or content sniffing, and no browser-conformance claim.

**Where it runs.** Decoding is still chosen once, at the existing decode point in `fetch`, before the content branch: `text/html` content types go to `_decode_html_body`, and the rest go to `_decode_body` unchanged. No new module, framework or dependency.

**Tests**, added to the existing fetch/formatter tests with controlled bytes through the real fetch-to-artifact path, next to the precedence, truncation and raw-body/hash cases already proposed:

- a commented-out `<meta charset=windows-1252>` before a healthy UTF-8 body: the UTF-8 text is unchanged
- an unclosed comment inside the window: no selection
- `<meta charset>` inside a quoted attribute of another tag: no selection
- a duplicate `charset` attribute: the first one wins
- a `<meta charset=windows-1252>` cut at byte 1,024: no selection
- `utf-7`, `rot_13`, `base64_codec` and `utf-16-foo` as header and as meta: each falls through to the next source, and with nothing after it the output equals today's `_decode_body` result
- a header `cp850` page with no meta: output identical to today
- a header `iso-8859-1` page with bytes 0x80 to 0x9F: decoded as windows-1252
- meta `utf-16le` and `utf-16`: read as UTF-8
- a header label outside the table followed by a valid meta: meta applies
- JSON, XML and `text/plain` with a meta-like string and legacy bytes: output unchanged

The implementation starts now on the branch, so the PR can follow shortly after your approval.
