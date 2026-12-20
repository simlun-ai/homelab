# Verify scheduled Trust OpenBao backups after the tools-volume fix

## Next step

Check the latest scheduled backup and isolated restore against the runbook.
The updated templates passed a one-off backup and restore on December 11.
The recovery notes lack a completed scheduled pair from after the tools-volume
fix. Record the scheduled result, including retention, repository check,
matching snapshot and digest, and the sealed restore state.

## Expected follow-ups

- With the R2 recovery point verified, settle the tooling and schedule for
  copying the complete encrypted restic repository to offline storage.
  Preserve a previously usable copy when refreshing it and test recovery
  from the offline copy.

## Sources

- [Archived one-off backup and restore receipts](../../.archive/2026-12-20/docs/experiments/trust/openbao-restore.md#6-verify-backups-after-the-rebuild)
- [Scheduled backup and restore checks](../../docs/installation/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
- [Offline R2 copy](../../docs/installation/trust-openbao-backups.md#offline-copy-of-r2)
