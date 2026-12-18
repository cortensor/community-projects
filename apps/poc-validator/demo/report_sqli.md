# Report: SQL injection in /user

**Endpoint:** `GET /user?id=<id>`

**Claim:** the `id` parameter is interpolated into a SQL query, so
`' OR 1=1 --` returns all users.

**Reproduction:** run `poc_sqli.py` against the target. If the response
contains more than one user record, the vulnerability is real.

**Suggested severity:** critical.

**Expected marker:** `LEAKED`
