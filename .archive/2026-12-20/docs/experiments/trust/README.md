# Trust installation experiments

- [Pi 4 UEFI discovery](pi-uefi.md) records the firmware and generic ISO tests, early network baseline and initial disk inventory.
- [Trust bootstrap and recovery experiments](bootstrap-notes.md) records coordinator KMS, early boot, RAID1 failover, Kubernetes and ZFS verification.
- [Trust Talos tooling rehearsals](talos-tooling.md) records disposable identity, config generation, 24-hour credentials and wrapped recovery exercises.
- [Disposable Certbot staging rehearsal](acme-staging.md) records the original issuance and renewal check on `ups-aux`.
- [ESO access check](eso-smoke.md) records the allow, deny and refresh checks against OpenBao.
- [Trust reinstall and OpenBao restore](openbao-restore.md) records the verified production recovery and links to the permanent restore runbook.

Use the [current Trust install and rebuild runbook](../../../../../docs/installation/02-trust.md)
for supported commands. Offline native coverage remains in [CI](../../../../../ci/README.md).
The separate [scheduled OpenBao restore check](../../../../../docs/installation/trust-openbao-backup-operations.md)
continues to verify snapshots in the deployed cluster.
