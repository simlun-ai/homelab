# Copy the Trust OpenBao R2 repository to offline storage

## Next step

Choose the copy tool, offline storage and refresh schedule. Use a
bucket-scoped read-only credential to copy all objects in the dedicated
R2 bucket, including the complete encrypted restic repository and its
metadata. Schedule copies outside the backup and pruning window.

## Expected follow-ups

- Keep the drive offline between copies. Preserve a usable previous copy
  through refresh and verification so an interrupted copy or a deletion
  in R2 cannot invalidate every recovery point.
- Verify repository integrity and rehearse an isolated restore from the
  offline copy without access to R2. Recover the restic password
  independently and keep decrypted secrets and Raft snapshots off
  workstation disk.
- Record the restore evidence and document the tested refresh and
  recovery procedures in the runbook and emergency guide.

## Sources

- [Offline copy of R2](../../../docs/backup-and-restore.md#offline-copy-of-r2)
- [Scheduled backup and restore receipts](../../done/0023-verify-openbao-scheduled-backups.md#scheduled-receipts)
- [Backup and restore schedules](../../../runbooks/trust-openbao-backup-operations.md)
- [Independent recovery material](../../../docs/backup-and-restore.md#independent-recovery-material)
