# Shared Talos identity enrollment

Continue the [installation cleanup](../done/0010-installation-guides.md)
on [PR #98](https://github.com/simlun-ai/homelab/pull/98). Give Trust and
Backup the same one-time enrollment command while preserving their
individual Talos authorities and disk unlock procedures.

- [x] Share `secrets-init` and the enrollment code, using the existing
      cluster profiles, tool pins and private records.
- [x] Align both installation guides on public validation, first enrollment,
      publication and in-memory validation. Keep rebuilds on the recovery path.
- [x] Check both scopes with disposable inputs, review smoke coverage and
      CI inputs, run local CI, verify documentation and stage for review.

The [shared target](../../clusters/common/talos-secrets.mk) replaces the
cluster-specific Python enrollment actions. Both guides validate the
public render before creating a Talos identity. Trust still enrolls its
coordinator KMS key separately. Existing installations reuse their records.

In an isolated checkout with a disposable Git submodule, both pinned
`talosctl` binaries passed `validate`, `secrets-init` and
`install-config-validate` using the public fake YubiKey and simulated
swap admission. Both refused repeat enrollment and preserved the original
ciphertext. Private publication and hardware touches remain part of the
[first-install verification](../todo/verify-first-install.md).

`CI_MOCK_SWAP=1 make ci` passed all 499 tests. The filtered build already
includes the shared Make fragment, scripts and tests. Active links, shell
examples and Make targets passed. The smoke suites already exercise the
installed identities. First enrollment writes a new record and stays out
of live smoke checks. No live cluster or OpenTofu commands ran.
