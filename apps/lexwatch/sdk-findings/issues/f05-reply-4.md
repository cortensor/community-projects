Understood. Implementation stays paused, and this is a proposal only. The label table, the new scanner and any browser-conformance claim are dropped.

**Owner.** `_decode_body` in `core_http.py` stays the only owner. Non-HTML content types never reach the new step.

**1. Explicit header charset: unchanged.** If `_CHARSET_RE` matches the `Content-Type`, decoding is exactly today's: the same label goes to `bytes.decode`, with the same `LookupError` fallback to UTF-8. No label is remapped, so `iso-8859-1`, `latin1` and `us-ascii` keep the codec Python gives them today.

**2. The supported meta case.** It is considered only when the content type contains `text/html` and has no `charset=` parameter. Then the first 1,024 bytes are read as ASCII for one declaration:
- `<meta charset=X>`, or
- `<meta http-equiv="Content-Type" content="...; charset=X">`.

Attribute order is free, quotes are optional, matching is case-insensitive, and `X` is extracted with the existing `_CHARSET_RE`.

Admission is a closed list of seven labels: `utf-8`, `utf8`, `windows-1252`, `cp1252`, `iso-8859-1`, `iso8859-1`, `latin1`. Each one is decoded with the Python codec of the same name, the same codec a header with that label gets today. Nothing outside the list is admitted, and `codecs.lookup` is not used for admission.

**3. Precedence.** Header charset, then an admitted meta label, then today's UTF-8 default. A meta label never overrides a header, and no BOM handling is added.

**4. Neighbours.** Every case below decodes exactly as today.

| Case | Warning |
|---|---|
| Meta label outside the list (`shift_jis`, `utf-16`, `x-user-defined`, an unknown name) | `HTML_META_CHARSET_UNSUPPORTED` |
| Two declarations in the window with different labels | `HTML_META_CHARSET_UNSUPPORTED` |
| Declaration starting after byte 1,024, a truncated tag, or an empty value | none (treated as no declaration) |
| Header label raises `LookupError` | none (today's fallback; meta is not consulted) |
| Declaration inside a comment or `<script>` in the window | not detected; stated as a limit in the docstring |

The warning goes through the existing `warnings` list, as `UNSUPPORTED_CONTENT_TYPE` already does, so a failed admission is visible and not hidden behind a fallback. If you would rather not add a warning code, it can be dropped, since nothing else depends on it.

**5. What this does not fix, stated separately.** I checked the 104 planalto.gov.br pages lexwatch reads:
- 6 declare a charset in a meta tag within the first 1,024 bytes (4 `windows-1252`, 1 `iso-8859-1`, 1 `iso8859-1`);
- 98 declare none, and planalto sent `Content-Type: text/html` with no charset when I reported this.

So this bounded option fixes the 6 and leaves the 98 as they are today. The raw fixture from the original report (`l8245.htm`, 108,750 bytes, invalid UTF-8 at byte 503) is one of the 98.

Fixing those needs a decision about unlabeled non-UTF-8 HTML. I am not proposing one here. The smallest step that does not hide anything would be a separate warning when an HTML decode replaced invalid bytes with U+FFFD. That changes no text and only adds a signal; I would open it as its own issue if you think it is worth discussing.

**Tests when unpaused**, one per row above, plus the existing explicit-header tests unchanged. My current branch implements the larger design and stays untouched. If you approve this scope, I will rebuild it on a new branch from `dev`.
