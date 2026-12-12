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
The operator confirmed the contents of both assigned Seagates can be
discarded and requested that the disks be wiped before continuing.
The first Talos wipe attempt stopped during preflight before sending a wipe
request. The helper now accepts whole-disk entries without a parent.
On 2026-12-12, the retry cleared both Seagates. A fresh Talos inventory
showed both whole disks with empty signature fields and no child partitions.
The first v1.14.8 ZFS-enabled boot waited on `ext-zfs-service`. The
machine configuration lacked the ZFS kernel module document required by
the service's `/dev/zfs` dependency.

## Next step

Apply the [ZFS kernel module patch](../../docs/installation/03-backup.md#recover-a-boot-waiting-on-the-zfs-service)
through the running Talos API. Verify cluster health and record the booted
v1.14.8 image before preparing key enrollment.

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
