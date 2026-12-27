# Verify scheduled Trust OpenBao backups after the tools-volume fix

## Outcome

On 2026-12-27 the operator supplied [scheduled Job receipts](../../runbooks/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
for two consecutive days. Both 03:00 backups completed retention and
repository checks. Each 05:00 isolated restore imported that morning's
snapshot and left OpenBao sealed. All four Jobs completed. Both CronJobs
were enabled and idle when inspected. Times are Europe/Stockholm.

## Completed work

- [x] Review the evidence after the tools volume increased to 256 MiB.
      The [December 11 one-off Jobs](../../.archive/2026-12-20/docs/experiments/trust/openbao-restore.md#6-verify-backups-after-the-rebuild)
      passed. The [December 18 manual restore](0004-centralize-openbao-secrets.md#isolated-restore-of-the-production-snapshot)
      matched an independently verified R2 snapshot. The [December 20 smoke tests](0007-cleanup.md#smoke-suites-on-2026-12-20)
      confirmed recent scheduled Job success without comparing receipts.
- [x] Identify the scheduled Jobs by CronJob owner and scheduled timestamp.
      Capture the Job names and filtered receipts below.
- [x] Match the full restic ID across all four receipts per day. Confirm
      matching `created_at` and Raft SHA-256, age below 24 hours and
      `sealed=true` on both restores.
- [x] Update the [backup documentation](../../docs/backup-and-restore.md)
      and verify the affected links.
- [x] Queue [offline R2 copies](../../docs/backup-and-restore.md#offline-copy-of-r2)
      separately. The scheduled restores read from R2. Recovery from an
      offline copy was outside this verification.

## Scheduled receipts

### 2026-12-26

`openbao-backup-29970840` and `openbao-restore-29970960`

```text
BACKUP COMPLETE id=f813b60a413765f52d521a75d58d7432f7cfc62107edfe1c245075cbd36e6fe3 created_at=1798250408 sha256=071d4da4761acc991a3ed508b8f945831c750f89f59fd0317e5da9224435efaa
RESTIC RETENTION PASSED id=f813b60a413765f52d521a75d58d7432f7cfc62107edfe1c245075cbd36e6fe3
RESTIC CHECK PASSED id=f813b60a413765f52d521a75d58d7432f7cfc62107edfe1c245075cbd36e6fe3
RESTORE PASSED id=f813b60a413765f52d521a75d58d7432f7cfc62107edfe1c245075cbd36e6fe3 created_at=1798250408 age=7236s sha256=071d4da4761acc991a3ed508b8f945831c750f89f59fd0317e5da9224435efaa sealed=true
```

### 2026-12-27

`openbao-backup-29972280` and `openbao-restore-29972400`

```text
BACKUP COMPLETE id=d71b21de670cedf4770255271d8ab37cf81161e26983258da2e648e49729d244 created_at=1798336808 sha256=ad06ed97bf34f9c0544ddcf2ad2bae1cf9dfc4a159c4631ca3ef36b7bd2a6bfb
RESTIC RETENTION PASSED id=d71b21de670cedf4770255271d8ab37cf81161e26983258da2e648e49729d244
RESTIC CHECK PASSED id=d71b21de670cedf4770255271d8ab37cf81161e26983258da2e648e49729d244
RESTORE PASSED id=d71b21de670cedf4770255271d8ab37cf81161e26983258da2e648e49729d244 created_at=1798336808 age=7238s sha256=ad06ed97bf34f9c0544ddcf2ad2bae1cf9dfc4a159c4631ca3ef36b7bd2a6bfb sealed=true
```
