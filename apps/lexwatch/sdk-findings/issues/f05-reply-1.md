Thanks for confirming on `dev`. I agree with the narrower scope and I'm dropping the blanket windows-1252 fallback. Here is the proposal.

**Where the change goes.** Only the `text/html` branch of `core_http`. A new `_decode_html_body(content_type, payload)` is called from that branch. `_decode_body` stays as it is, so JSON, XML, `text/*` and unlabeled non-HTML responses keep their current behavior.

**Declared-encoding precedence**, first match wins:

1. BOM: UTF-8 (`EF BB BF`), UTF-16LE (`FF FE`) and UTF-16BE (`FE FF`). The BOM wins over any label, as in the WHATWG decode algorithm.
2. `Content-Type` header `charset=`, if the label resolves.
3. A prescan of the first 1024 bytes for `<meta charset=…>` or `<meta http-equiv="Content-Type" content="…charset=…">`, if the label resolves.
4. Otherwise, today's behavior: UTF-8 with `errors="replace"`.

**Label handling.**
- Labels are trimmed and lowercased, then resolved with `codecs.lookup`.
- Three labels follow the WHATWG table: `iso-8859-1`, `latin1` and `us-ascii` resolve to windows-1252.
- A meta label of `utf-16*` resolves to UTF-8. This follows the spec, because a document that can be prescanned as ASCII is not UTF-16.
- An unknown or malformed label is ignored, and the next source applies. It never raises.

**Conflicts.** BOM beats header, and header beats meta. A meta tag never overrides a header that resolves.

**Truncated bodies.** The prescan reads only the bytes already received, capped at 1024. A body cut at `max_bytes` is decoded with the same `errors="replace"` as today.

**Unchanged.** URL and redirect policy, byte limits, `raw_body`, the hash, and every non-HTML branch. No new dependency and no retry.

**Tests**, all in the existing fetch provider test module, using controlled bytes through the real fetch-to-artifact path:

- Unlabeled UTF-8 HTML is unchanged.
- A header-labeled windows-1252 page is unchanged.
- `<meta charset>` and `http-equiv` windows-1252 pages decode correctly.
- Conflicts: a BOM against a header, and a header against meta.
- An unknown header label falls through to meta. An unknown meta label falls back to UTF-8.
- A body truncated inside the prescan window.
- JSON, XML and `text/plain` with legacy bytes keep their current output.
- `raw_body` and the hash are identical before and after.

An unlabeled legacy page with no meta still decodes as UTF-8 under this proposal. That case stays out of scope unless you want to discuss it separately.

ETA: a PR within 12 hours, today (17 Dec, Pacific).
