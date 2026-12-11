# Set up Backup and Garage

## Status

In progress. The [post-recovery KMS check](../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
passed on 2026-12-11. After the cold boot of `backup-cp1`,
`install-status` reported `STATE` and `EPHEMERAL` ready with LUKS2.

## Next step

Run the [Backup smoke suite](../../docs/installation/03-backup.md#smoke-test-the-running-installation)
to verify the enrolled node, running Talos release and schematic, and OS
mirror. Prepare the Backup Kubernetes bootstrap and readiness procedure.

## Expected follow-ups

- Bootstrap Backup Kubernetes, verify readiness, and manually commission
  its encrypted ZFS data mirror. Add the pool and key checks to Backup's
  smoke suite.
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
