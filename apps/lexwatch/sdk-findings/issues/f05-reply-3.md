Correction to my previous comment. I wrote that every other header-labeled HTML page decodes as today. That is too strong. I compared each label in the table against what `codecs.lookup` resolves it to on `dev`:

- **71 labels Python does not know** (`windows-874`, `x-cp1252`, `cn-big5`, `unicode`, `koi8`, `iso88591`, …). Today these hit `LookupError` and decode as UTF-8. With the table they decode with the listed codec.
- **38 labels Python resolves to a different codec than the WHATWG one:**
  - windows-1252: the `ascii` / `iso-8859-1` aliases (12), as disclosed
  - windows-1254: the `iso-8859-9` / `latin5` aliases (7), so 0x80 to 0x9F become `€`, `‚`, … instead of C1 controls
  - windows-874: `tis-620`, `iso-8859-11`, `iso8859-11` (3)
  - gb18030: `gb2312`, `gbk`, `chinese`, `csiso58gb231280`, `iso-ir-58` (5)
  - big5hkscs: `big5`, `csbig5` (2)
  - cp932: `shift_jis`, `shift-jis`, `sjis`, `csshiftjis` (4)
  - cp949: `euc-kr`, `korean`, `ks_c_5601-1987`, `ksc5601` (4)
  - utf-16-le: `utf-16` (1). Without a BOM this is the same on little-endian hosts. A BOM is already handled earlier.

The multi-byte replacements are supersets. Bytes that decoded before still decode, apart from a few vendor mappings. One example: Shift_JIS `81 60` is U+301C under `shift_jis` and U+FF5E under `cp932`. Labels that contain `:` (`iso_8859-1:1987`) can only arrive through meta, because the existing header regex stops at `:`.

The PR body will carry the full list. If you'd rather keep today's codec for labels that `codecs.lookup` already resolves, I can narrow the table to that. The fallthrough and the prescan stay the same either way.

One fix to my own description: inside a single `<meta>`, a `charset` attribute now overrides an earlier `content` charset, per the prescan steps. A test covers it.
