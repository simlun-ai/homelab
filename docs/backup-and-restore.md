# Backup and Restore

Trust runs scheduled OpenBao backups and isolated restores. The
[production restore](../runbooks/trust-recovery.md#clean-reinstall-and-openbao-recovery)
from a scheduled backup passed on 2026-12-08. After the tools volume limit
increased, a one-off backup and isolated restore passed on 2026-12-11.
[Verify the scheduled pair][backups-work] after that change.

## Recovery goals

Recover Trust without its original node/disks, a running OpenBao instance, or another homelab cluster. Credentials, decryption/unseal material, encrypted payloads, helpers, and protocol metadata must be independently accessible.

Recovery follows the [secret-handling boundary](security/security.md#secret-handling-boundary), [storage ownership rules](layout.md#provisioning-and-storage-ownership), and [manual startup policy](layout.md#power-loss-shutdown-and-manual-startup).

## OpenBao online backups

**Decision:** Trust's OpenBao uses integrated Raft storage. A scheduled job inside Trust exports application-consistent online Raft snapshots through the snapshot API while OpenBao runs, then backs them up with restic directly to **Cloudflare R2**. The [backup and restore runbook](../runbooks/trust-openbao-backup-operations.md) covers scheduled backups in the production namespace and a morning restore into a separate OpenBao Helm release on Trust.

| Item | Requirement / open decision |
| --- | --- |
| Destination | Private R2 bucket with a dedicated restic repository. The account, endpoint, bucket, and repository path are wrapped together in `secrets/wrapped/trust-openbao-r2-repository-r1.json` at the pinned private submodule revision. |
| Encryption | Restic encrypts the repository. Keep its password independently recoverable. |
| Transfer | Stage the Raft snapshot on Trust in bounded memory-backed storage and back it up directly to R2. |
| Authentication | [Scoped snapshot access and separate R2 writer and reader credentials](../runbooks/trust-openbao-backup-operations.md#configure-the-backup-repository). |
| Schedule / retention | Backup at 03:00 and restore at 05:00 Europe/Stockholm. The backup Job applies the [Trust retention policy](#restic-repository-maintenance) after successful uploads. |
| Verification | Mark completed snapshots after a successful upload, check restic repository structure after backup, and verify the selected snapshot by restoring it to the rehearsal release. |

Provision job credentials without circular recovery dependencies. R2 restore credentials may differ from upload credentials. Keep public destination/object metadata in the recovery guide; protect actual credentials under the [HMAC wrapping protocol](security/security.md#challenges-derivation-and-wrapped-credentials).

### Restic repository maintenance

After publishing a completed snapshot, the backup Job applies retention with
[`restic forget --prune`](https://restic.readthedocs.io/en/v0.18.1/060_forget.html), then verifies repository structure with `restic check`.
Retention applies to snapshots from host `trust-openbao` tagged
`trust-openbao-complete`. Restic applies all four rules and keeps snapshots that
match any rule. Each window is measured back from the latest completed snapshot.

| Snapshot frequency | Retention window |
| --- | --- |
| Daily | 7 days |
| Weekly | 30 days |
| Monthly | 1 year |
| Yearly | 5 years |

The windows overlap and can span partial calendar periods. For sizing, allow
up to 34 completed snapshots per backup set. That counts up to 8 daily,
6 weekly, 13 monthly and 6 yearly periods plus one oldest-snapshot fallback.

### Offline copy of R2

Use a bucket-scoped credential to copy all R2 data, including the complete
encrypted restic repository and its metadata. Keep the drive offline between
copies and retain a previous usable copy so deletions cannot propagate to
every recovery point. [Tooling, schedule and restore verification][backups-work]
remain open.

## Independent recovery material

Use the [YubiKey or offline golden-key path](security/security.md#core-secret-foundation). For wrapped secrets, also recover the encrypted payload, root-key generation, and exact identifier/public protocol parameters. Track revisions and explicitly select recovery records under the [rotation policy](security/rotation-and-rollback.md); [strong rollback enforcement][recovery-work] is deferred. Preserve any independently trusted freshness metadata if introduced later. The [v1 record and rotation rules](security/security.md#updates-rotation-and-recovery) apply.

| Material | Needed for / independence requirement |
| --- | --- |
| Wrapped R2 repository locator, read-only credential, and restic password | Retrieve snapshots before OpenBao is restored. Keep these records accessible independently of Trust and R2. |
| OpenBao unseal/recovery material and wrapped payload | Access restored data without the original Trust instance or disks. |
| Restic repository password | Recover independently before opening an R2 or offline repository copy. |
| Disk-unlock material | Access surviving or replacement storage without relying on that storage already being unlocked. |
| OpenBao transit key versions and Talos sealed payloads | Restore KMS unlock for Backup, Pi, and Metal; retain every key version needed by surviving disks. |
| [Wrapped Transit test ciphertexts](../secrets/yubikey.md#transit-recovery-checks) | Keep one per required Talos key version in the private records repository, independent of the snapshot being checked. |
| Trust-hosted KMS adapter deployment configuration | Re-establish each endpoint, TLS, and authorization through its Trust service account before dependent nodes unlock. |
| Trust coordinator KMS configuration, wrapped credentials, and sealed disk payloads | Rebuild Trust's independent unlock service without its original coordinator or OpenBao; [recovery copies, locations and procedure][recovery-work] remain open. |
| Talos bootstrap/administration material | Rebuild Trust before its control plane or OpenBao is usable. |
| Helpers, protocol metadata, compatible tools | Obtainable without the failed homelab. |

The [manifest](../secrets/manifest.json) maps durable wrapped records to
files in the private `homelab-secrets` submodule. Only the coordinator
stores its wrapped ACME/TLS state, archives and any
[separate public chain](security/encrypted-record-storage.md#production-public-certificate).
After SD-card loss,
[recreate that state](security/encrypted-record-storage.md#acme-state-replacement)
using the preserved Cloudflare credential. See [YubiKey recovery dependencies](../secrets/yubikey.md)
and the [secret handling policy](security/security.md). Other [recovery artifact locations][recovery-work] remain TBD.

## OpenBao disaster recovery rehearsal

The [daily rehearsal](../runbooks/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
requires a running Trust cluster. It imports a completed R2 snapshot less
than 24 hours old into a second OpenBao release and leaves it sealed.
Keep the release installed. Each restore replaces its disposable Raft
claim. Production has a separate claim and remains online.

On 2026-12-18 the operator matched a fresh rehearsal import to an
independently verified production snapshot. After unsealing with the
original share, the restored `talos-backup` v1 key decrypted the saved
test ciphertext. The operator [resealed the instance and resumed the schedule](../runbooks/trust-openbao-backup-operations.md#reseal-and-resume-the-restore-schedule).
This tested key recovery separately from the daily import and from
[booting Backup through its KMS adapter](../runbooks/backup-recovery.md#verify-backup-kms-after-trust-recovery).

## Trust restore outline

Recover/verify the [coordinator bootstrap KMS](security/security.md#trust-bootstrap-kms) before Trust system-volume unlock. Router/network, DNS, and public NTP must work independently; Internet is an accepted cold-start dependency. Test [coordinator-loss recovery][recovery-work] without OpenBao or plaintext secrets on workstation disk. If the certificate expires, [recover it over SSH](../runbooks/trust-kms-cloudflare.md#check-an-existing-certificate) under the same constraints. The [draft KMS recovery gate](security/trust-bootstrap-kms.md#independent-coordinator-loss-recovery-gate) proposes rebuilding from preserved wrapped node-key generations and lists the still-unresolved recovery copies, locations, UUID-change and LUKS-header requirements; it does not establish a working restore procedure.

For an intact coordinator, [check the locked listener](../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener).
Before reinstalling Trust, start with [independent OpenBao recovery](../runbooks/trust-openbao-restore.md#prepare-independent-recovery).
See the [Emergency Recovery Guide's restore outline](emergency-recovery-guide.md#restore-trust-and-openbao).

After restoring OpenBao, verify Transit key versions and KMS adapter
readiness before starting dependent nodes. Check snapshot coverage after
key creation or rotation against `recovery.requiredVersions` in each
[Transit declaration](../secrets/openbao/transit/). [Enroll test ciphertexts](../runbooks/talos-kms-adapter.md#preserve-transit-recovery-checks)
on the original instance. During a production restore, decrypt those
records before releasing the Services. The backup receipt alone cannot
establish that the original keys survived. An older snapshot may
lack keys required by newer disks. The [startup dependency](security/security.md#talos-kms-adapter)
must not depend on an encrypted Backup, Pi, or Metal node.

## Wrapped-record backups

[Backup planning][coverage-work] must establish where to keep independent copies of wrapped records and how to restore them. The [Emergency Recovery Guide](emergency-recovery-guide.md) remains a draft until its [commands and metadata are tested][recovery-work].

## Other backup coverage

Garage runs on Backup. An [internal S3 check](../runbooks/backup.md#verify-the-garage-server)
verified that an object survived pod replacement on the original encrypted
volumes. The operator workstation [verified signed uploads and downloads
over HTTPS](../runbooks/backup.md#verify-garage-https) with disposable
data. Before relying on Garage, verify each backup client's network path
and restore representative data, including multipart objects. Check for
the [multipart checksum issue](../runbooks/backup.md#verify-garage-https)
when using a single GET. [Coverage, schedules and retention][coverage-work] remain open.
[Rebinding the original Garage volumes](../runbooks/backup-recovery.md#recover-garage-bindings)
after an OS reinstall requires an intact mirror. Both the [reinstall rehearsal][recovery-work] and
[recovery after losing the mirror][coverage-work] remain untested.

Trust's OpenBao Raft snapshots use Cloudflare R2 as described above. [Manual pools, cluster state and supporting hosts][coverage-work] still need explicit coverage. The inventory's restore disk does not establish a backup policy.

## Planned work

Required drill scenarios and completion evidence belong in [recovery procedures](security/recovery-procedures.md). Recovery is verified only after successful testing on the required target.

Test [independent coordinator recovery][recovery-work] and [rebuilding Trust after total hardware loss](../.worklog/todo/2-nice-to-have/recover-trust-hardware-loss.md).
Complete, test and distribute the recovery guide. See [YubiKey setup](security/security.md#yubikey-configuration-runbook)
and the [runbook index](layout.md#central-runbooks).

## Upstream references

- [OpenBao Raft snapshot API](https://openbao.org/docs/api/system/storage/raft/).
- [OpenBao Raft commands](https://openbao.org/docs/commands/operator/raft/).
- [OpenBao security model](https://openbao.org/docs/internals/security/).
- [OpenBao Raft storage configuration](https://openbao.org/docs/configuration/storage/raft/).
- [Docker tmpfs mounts](https://docs.docker.com/engine/storage/tmpfs/) (including host swap caveats).

[recovery-work]: ../.worklog/todo/1-planned/prepare-independent-recovery.md
[coverage-work]: ../.worklog/todo/1-planned/plan-other-backup-coverage.md
[backups-work]: ../.worklog/todo/1-planned/verify-openbao-scheduled-backups.md
