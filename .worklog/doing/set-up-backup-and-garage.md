# Set up Backup and Garage

## Status

In progress. Track the rollout in successive PRs from `main`, beginning
with the post-recovery KMS check.

## Next step

Run the documented controlled cold boot of `backup-cp1` from its installed
mirror. Verify that the recovered Trust adapter unlocks Backup's `STATE`
and `EPHEMERAL` volumes, then record the result. The first encrypted boot
passed before the Trust recovery exercise. The exercise verified Transit and
the adapter endpoint, with a Backup unlock still to verify.

## Expected follow-ups

- Bootstrap Backup Kubernetes and manually commission its encrypted ZFS data
  mirror. Add the pool and key checks to Backup's smoke suite.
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
