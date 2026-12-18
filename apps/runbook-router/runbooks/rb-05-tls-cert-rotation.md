---
name: rb-05-tls-cert-rotation
description: Check certificate expiry and rotate a certificate without dropping connections.
status: verified
risk: low
tags: [tls, security, certificate]
keywords: [인증서, 만료, tls, certificate, expires, expiry, expiring, check certificate, rotation, openssl]
version: 1
verification:
  - the served not-after date is at least 60 days away
  - the chain verifies against the system trust store
  - no TLS handshake errors for 24 hours
---

<!--marker:RB-05S-->

## Summary

TLS certificate expiry and rotation. Check certificate expiry and rotate a certificate without dropping connections.

## When to use

Use when the certificate monitor warns about expiry on a public endpoint, or when a certificate must be replaced ahead of its retirement.

## Triage (first 5 minutes)

Check the served certificate with `openssl s_client -connect api.example.com:443 -servername api.example.com | openssl x509 -noout -dates` and record the not-after date; this reads what clients actually get, not what the secret store holds.

Confirm whether the certificate is issued by the ACME client or was uploaded manually.

Re-check from outside the cluster; an internal check can pass while the load balancer serves an older certificate.

## Rotation steps

For ACME, run the renewal job and confirm the certificate file timestamp changed.

For uploaded certificates, load the new certificate and key side by side with the old pair and reload the listener rather than restarting it.

After 24 hours without errors, remove the old key material from both the host and the secret store.


## Guardrails

- Rotating a production certificate needs a change ticket (CHG) signed by the platform lead; on-call may diagnose and prepare, but not rotate without it.
- Renewing only the leaf certificate leaves an expired intermediate in the chain.
- Removing the old key before connections drain breaks long-lived websocket clients.

## Verification

- the served not-after date is at least 60 days away
- the chain verifies against the system trust store
- no TLS handshake errors for 24 hours

<!--marker:RB-05E-->
