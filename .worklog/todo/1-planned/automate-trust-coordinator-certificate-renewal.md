# Automate Trust coordinator certificate renewal

## Next step

Plan how Certbot on `ups-aux` can renew the certificate for
`kms.k8s-aux.simlun.se` and reload the running KMS listener without
operator intervention. Today, [TLS authorization](../../../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
checks for renewal. Running Certbot separately leaves the listener serving
the old certificate until restart and reauthorization.

Decide how to recover renewed state after a restart. The
[storage policy](../../../docs/security/encrypted-record-storage.md#acme-state-replacement)
requires fresh workstation and YubiKey operations to publish updated
ciphertext. Never cache wrapping keys or raw HMAC responses.

## Expected follow-ups

- [ ] Keep Cloudflare and ACME credentials in memory for the authorized
      process lifetime. Schedule renewal and reload the verified certificate
      independently of the one-hour Trust boot window.
- [ ] Verify a due production renewal and confirm the listener serves the
      renewed certificate. The previous production check reused the existing
      certificate.
- [ ] Verify recovery from an expired certificate over SSH without depending
      on the KMS listener, Trust or OpenBao.

## Scope decision

The operator dropped the separate authorization failure review, lifecycle
drills, network and time review, and memory soak test from the plan.

## Sources

- [Coordinator credential lifetimes](../../../docs/security/coordinator-sessions.md#separate-lifetimes)
- [Production Certbot lifecycle](../../../runbooks/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery)
