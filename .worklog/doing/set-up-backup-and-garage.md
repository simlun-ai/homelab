# Set up Backup and Garage

## Status

In progress. The [post-recovery KMS check](../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
passed on 2026-12-11. After the cold boot of `backup-cp1`,
`install-status` reported `STATE` and `EPHEMERAL` ready with LUKS2.
All six Backup smoke checks passed on the same boot.
The [bootstrap PR](https://github.com/simlun-ai/homelab/pull/95) records the
verification and adds the bootstrap and readiness targets.
Kubernetes bootstrap and cluster health passed on 2026-12-11, including
node readiness, schedulability, kube-proxy, and CoreDNS.
The [live storage inventory](../../docs/installation/03-backup.md#inventory-the-data-disks)
matched both Seagate drives. Talos detected an existing ZFS signature with
the same label on each drive. The running image has no ZFS extension.

## Next step

Use the [read-only pool scan](../../docs/installation/03-backup.md#identify-the-existing-zfs-pool)
to identify the existing pool and its members before deciding whether to
preserve, recover, or repurpose the disks. Keep the two drives detached
from Backup if testing the ZFS-enabled installer before that decision.

## Expected follow-ups

- Manually commission Backup's encrypted ZFS data mirror. Add the pool and
  key checks to Backup's smoke suite.
- Deploy and verify Garage before Pi workloads start accumulating data you
  want to keep. Use disposable data to test S3 upload and readback. Verify
  initial delivery from Trust's certificate factory. At the first renewal,
  confirm Garage serves the renewed certificate.
- Add Headlamp and smoke checks as services come online. Once there are
  persistent workloads, configure their backup clients and verify retention
  and real restores under the [backup coverage plan](../todo/plan-other-backup-coverage.md).

## Sources

- [Backup post-recovery KMS check](../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
- [Production restore results](../../docs/experiments/trust/openbao-restore.md#4-restore-and-validate-production-openbao)
- [Installation roadmap](../../docs/installation/README.md#main-todo-list)
- [Certificate factory](../../docs/clusters.md#certificate-factory)
