# Automate Trust coordinator certificate renewal

## Goal

Renew the production certificate for `kms.k8s-aux.simlun.se` on `ups-aux`
and reload the running listener without operator intervention after initial
workstation authorization. Keep renewal independent of Trust, OpenBao and
the one-hour KMS boot window.

## Current behavior

[TLS authorization](../../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
checks for renewal. The transient Certbot job discards its credentials
on exit. A separate renewal leaves the listener serving the old certificate
until restart and reauthorization. The previous production check reused
the existing certificate.

## Storage decision

The operator chose to separate the renewable public certificate and chain
from the YubiKey-wrapped ACME account and TLS private keys. A routine
same-key renewal should survive a restart without another issuance or
a YubiKey touch to save it. Restart still requires workstation authorization
to recover the private keys and the separately wrapped Cloudflare token.

Changes to the protected record still require fresh YubiKey operations
under the [storage policy](../../docs/security/encrypted-record-storage.md#acme-state-replacement).
Never cache wrapping keys or raw HMAC responses.

## Storage checkpoint

The updated helpers use the existing wrapped snapshot as the source of
keys and trusted configuration. They select a [public chain](../../docs/security/encrypted-record-storage.md#production-public-certificate)
by the digest of that record. First recovery can start from the embedded
certificate. Subsequent recoveries load the saved chain into the protected
Certbot workspace before the renewal check. Staging still uses wrapped
snapshots alone.

The [offline rehearsal](../../tests/test_trust_kms_acme_chain.py) used a
disposable CA and simulated Certbot and SSH. It exercised renewal from
expired input, reuse across recovery with identical ciphertext, identity
replacement, stale updates, invalid files and interrupted publication.
OpenSSL performed the trust checks. The existing [Trust smoke test](../../clusters/trust/smoke-tests/lan_endpoints.py)
checks the live endpoint. The coordinator's new `kms-acme-status` reports
the saved fingerprint and expiry for comparison with `kms-tls-status`.

The focused KMS tests, `CI_MOCK_SWAP=1 make ci`, local link and anchor
checks, and Make dry runs passed. The Docker context and helper stage
already include the affected scripts, tests and Ansible playbook.

The storage change awaits review. No helpers have been installed on
`ups-aux` and no live ACME requests have run for this checkpoint.

## Next step

Add a shared, read-only Make target that reports the expiry time and
remaining lifetime (TTL) of every TLS certificate in use on the selected
UPS coordinator or cluster. Start with `ups-aux`, Trust and Backup. Prepare
the same interface for Pi, Metal, `ups-pi` and `ups-metal`.

Discover cert-manager `Certificate` resources dynamically across all
namespaces. Include certificates issued elsewhere, such as the certificates
Trust supplies to [Backup](../../docs/clusters.md#certificate-factory).
Known endpoints such as the KMS on `ups-aux` can be configured explicitly.
Read actual expiry dates and distinguish saved certificates from those
currently served when they differ.

## Plan

- [x] Trace the current workstation, Certbot and listener flows and identify
      the persistence decision.
- [x] Separate renewable public material from protected state in the design.
- [x] Define the public certificate file and document the narrow exception
      to ciphertext-only storage. Keep Certbot configuration and private
      material out of that file.
- [x] Implement and test publication and recovery with existing wrapped
      records, including first use, interrupted updates and expired input.
      Report the saved and served certificate fingerprints and expiry.
- [ ] Implement, document and test the per-coordinator and per-cluster TLS
      lifetime report, including dynamic cert-manager discovery.
- [ ] Verify first recovery and reuse with matching coordinator and
      workstation helpers on `ups-aux`. Compare saved and served status.
- [ ] Agree on which process holds renewal credentials and how its lifetime
      follows TLS authorization before implementing the scheduler.
- [ ] Authorize the Cloudflare token and ACME state in memory for the
      process lifetime. Keep Certbot files in its isolated `noswap` tmpfs
      and discard credentials when authorization ends.
- [ ] Schedule due-only checks, prevent overlapping runs and retry failures
      without replacing a valid certificate. Report status without secrets.
- [ ] Validate the renewed chain, hostname, dates and key continuity before
      reload. Preserve the KMS window and its deadline. Stop serving an
      expired certificate if renewal fails.
- [ ] Exercise renewal, reuse, invalid results, retries, reload and restart
      recovery offline with disposable fixtures. Check the certificate
      served to a new TLS connection and the KMS state across reload.
- [ ] Update Ansible, operator commands, smoke checks and runbooks. Run
      local CI and rehearse the rollout with staging credentials before
      enabling production renewal.
- [ ] Verify a naturally due production renewal on `ups-aux`. Compare the
      served fingerprint and expiry before and after reload.
- [ ] Verify recovery from an expired certificate over SSH independently
      of the listener, Trust and OpenBao.
- [ ] Record results, remaining follow-ups and the operator handoff. Close
      the worklog when verification is complete.

## Scope decision

The operator dropped the separate authorization failure review, lifecycle
drills, network and time review, and memory soak test from the plan.

## Sources

- [Coordinator credential lifetimes](../../docs/security/coordinator-sessions.md#separate-lifetimes)
- [Production Certbot lifecycle](../../runbooks/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery)
