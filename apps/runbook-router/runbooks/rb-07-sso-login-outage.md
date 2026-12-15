---
name: rb-07-sso-login-outage
description: Diagnose login failures caused by an identity provider change.
status: verified
risk: low
tags: [sso, auth, oncall]
keywords: [SSO, 로그인, saml, InvalidSignature, IdP, 인증]
version: 1
verification:
  - a test user from each group logs in through SSO
  - no `InvalidSignature` entries for 15 minutes
  - the configured thumbprint matches the IdP metadata
---

<!--marker:RB-07S-->

## Summary

SSO login failures. Diagnose login failures caused by an identity provider change.

## When to use

Use when users cannot log in and the application log shows SAML signature, assertion or clock-skew errors.

## Triage (first 5 minutes)

When users suddenly get `InvalidSignature` from SSO, compare the IdP signing certificate thumbprint in the current metadata with the one configured in our service provider.

Read the exact SAML error; `InvalidSignature` points at the certificate, a clock error points at NTP, and `Audience` points at a wrong entity id.

Confirm whether the failure affects every user or only users added in the last hour.

## Fixes

Update the metadata from the IdP and restart the service provider pods one at a time.

If only new users fail, check group mapping and the assertion attribute names.

Record the thumbprint before and after the change in the incident channel.


## Guardrails

- Disabling SSO enforcement requires security approval; on-call must not turn enforcement off or create local accounts as a workaround.
- Do not edit the IdP metadata by hand; always import the published document.

## Verification

- a test user from each group logs in through SSO
- no `InvalidSignature` entries for 15 minutes
- the configured thumbprint matches the IdP metadata

<!--marker:RB-07E-->
