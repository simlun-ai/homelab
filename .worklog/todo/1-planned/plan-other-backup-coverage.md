# Plan backup coverage beyond OpenBao

## Next step

List the data and recovery material that still lack an explicit backup and
restore policy. Cover manual pools, cluster state, supporting hosts, and
wrapped records. Identify the needed recovery copies and how to obtain them
without the service or host being recovered.

## Expected follow-ups

- Set storage targets, retention, schedules, and recovery procedures for
  each approved scope. [Garage on Backup](../../done/0006-set-up-backup-and-garage.md)
  passed persistence and signed HTTPS tests with disposable data.
- From each actual Garage client, verify DNS and TCP connectivity to
  `s3.k8s-aux.simlun.se:443` and validate the TLS chain and hostname.
  Define how to issue, deliver, rotate and revoke long-lived S3 keys.
  Verify each key's bucket permissions and confirm revoked keys fail.
- [ ] Update the [Garage user guide](../../../docs/user-guide.md#garage) and
      verify the endpoint and client setup with a newly issued key.
- Measure [Garage metadata performance](../../../docs/garage-storage.md)
  during representative backup and restore runs on the shared HDD mirror.
  Record throughput and latency before deciding whether to change storage.
- Plan for loss of both `backup-data` disks. Decide what needs a separate
  copy and what can be rebuilt from clients. Rehearse recovery on fresh
  storage and verify objects and access without the original mirror.
- Back up and restore representative workload data with each client's own
  software. Include multipart objects and compare restored content with the
  original. Check the [single-GET checksum issue](../../../runbooks/backup.md#verify-garage-https)
  before relying on a client. Record verified recovery steps in the
  [independent recovery guide work](prepare-independent-recovery.md).

## Sources

- [Other backup coverage](../../../docs/backup-and-restore.md#other-backup-coverage)
- [Independent recovery material](../../../docs/backup-and-restore.md#independent-recovery-material)
- [Wrapped-record backups](../../../docs/backup-and-restore.md#wrapped-record-backups)
