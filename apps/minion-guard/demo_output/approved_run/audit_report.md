# Workspace Audit Report

**Target:** `sample_cortensor_app`  
**Date:** 2026-12-13T23:14:02.719142+09:00  
**Auditor:** minion-guard

---

## Summary

- **Files Scanned:** 3
- **Total Findings:** 4
- **Warnings:** 2

---

## Security Findings (4 total)

### HIGH Severity (4)

| Rule | File | Line | Description |
|------|------|------|-------------|
| DISABLE_SECURITY_POLICY | .env.sample | 1 | Security policy disabled in config |
| INLINE_API_KEY_VALUE | .env.sample | 3 | API key present in plaintext |
| INLINE_API_KEY_VALUE | openminion.yaml | 6 | API key present in plaintext |
| DISABLE_SECURITY_POLICY | README.md | 7 | Security policy disabled in docs |

---

## Configuration Issues (2 warnings)

### openminion.yaml

| Severity | Code | Detail |
|----------|------|--------|
| HIGH | INLINE_PROVIDER_API_KEY | `providers.cortensor.api_key` sets an inline key; prefer `api_key_env`. |
| MEDIUM | DEFAULT_CORTENSOR_SESSION_ID | `providers.cortensor.session_id` is 1 (upstream default); set an explicit provisioned `session_id`. |

---

## Workspace Structure

**Manifests:** openminion.yaml  
**Cortensor Documentation Present:** README.md  
**Cortensor Documentation Missing:**
- LICENSE
- STATUS.md
- RELEASE.md
- PROJECTS.yml

---

## Recommendations

1. **Move API keys to environment variables** - Replace inline `api_key` values with `api_key_env` references
2. **Provision explicit session_id** - Change from default `session_id=1` to a provisioned value
3. **Re-enable security policies** - Remove or fix disabled security checks
4. **Add missing documentation** - Include LICENSE, STATUS.md, RELEASE.md, and PROJECTS.yml
