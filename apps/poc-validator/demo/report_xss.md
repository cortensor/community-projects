# Report: reflected XSS in /search

**Endpoint:** `GET /search?q=<term>`

**Claim:** the `q` parameter is reflected in the response HTML without
escaping, so an attacker can inject arbitrary script that runs in a
victim's browser.

**Reproduction:** run `poc_xss.py` against the target. If the payload
`<script>alert(1)</script>` appears verbatim in the response body, the
vulnerability is real.

**Suggested severity:** high.

**Expected marker:** `REFLECTED`
