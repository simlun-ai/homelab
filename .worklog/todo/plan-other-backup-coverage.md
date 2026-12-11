# Plan backup coverage beyond OpenBao

## Next step

List the data and recovery material that still lack an explicit backup and
restore policy. Cover manual pools, cluster state, supporting hosts, and
wrapped records. Identify the needed recovery copies and how to obtain them
without the service or host being recovered.

## Expected follow-ups

- Set storage targets, retention, schedules, and recovery procedures for
  each approved scope. Garage-dependent rollout follows the [Backup
  installation](verify-backup-kms-after-trust-recovery.md).
- Rehearse restores on the relevant targets and update the
  [independent recovery guide work](prepare-independent-recovery.md) with
  verified inputs and results.

## Sources

- [Other backup coverage](../../docs/backup-and-restore.md#other-backup-coverage)
- [Independent recovery material](../../docs/backup-and-restore.md#independent-recovery-material)
- [Wrapped-record backups](../../docs/backup-and-restore.md#wrapped-record-backups)
