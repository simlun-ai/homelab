# Plan backup coverage beyond OpenBao

## Next step

List the data and recovery material that still lack an explicit backup and
restore policy. Cover manual pools, cluster state, supporting hosts, and
wrapped records. Identify the needed recovery copies and how to obtain them
without the service or host being recovered.

## Expected follow-ups

- Set storage targets, retention, schedules, and recovery procedures for
  each approved scope. [Garage on Backup](../done/0006-set-up-backup-and-garage.md)
  passed persistence and signed HTTPS tests with disposable data.
- From each actual Garage client, verify DNS and TCP connectivity to
  `s3.k8s-aux.simlun.se:443` and validate the TLS chain and hostname.
  Configure a scoped key with access to the intended bucket.
- Back up and restore representative workload data with each client's own
  software. Include multipart objects and compare restored content with the
  original. Check the [single-GET checksum issue](../../docs/installation/03-backup.md#verify-garage-https)
  before relying on a client. Record verified recovery steps in the
  [independent recovery guide work](prepare-independent-recovery.md).

## Sources

- [Other backup coverage](../../docs/backup-and-restore.md#other-backup-coverage)
- [Independent recovery material](../../docs/backup-and-restore.md#independent-recovery-material)
- [Wrapped-record backups](../../docs/backup-and-restore.md#wrapped-record-backups)
