# Backup and Restore

Trust runs scheduled OpenBao backups and isolated restores. The
[production restore](installation/02-trust.md#clean-reinstall-and-openbao-recovery)
from a scheduled backup passed on 2026-12-08. After the tools volume limit
increased, a one-off backup and isolated restore passed on 2026-12-11.

## Recovery goals

Recover Trust without its original node/disks, a running OpenBao instance, or another homelab cluster. Credentials, decryption/unseal material, encrypted payloads, helpers, and protocol metadata must be independently accessible.

Recovery follows the [secret-handling boundary](security/security.md#secret-handling-boundary), [storage ownership rules](layout.md#provisioning-and-storage-ownership), and [manual startup policy](layout.md#power-loss-shutdown-and-manual-startup).

## OpenBao online backups

**Decision:** Trust's OpenBao uses integrated Raft storage. A scheduled job inside Trust exports application-consistent online Raft snapshots through the snapshot API while OpenBao runs, then backs them up with restic directly to **Cloudflare R2**. The [Trust snapshot milestone](installation/trust-openbao-backups.md) covers scheduled backups in the production namespace and a morning restore into a separate OpenBao Helm release on Trust.

| Item | Requirement / open decision |
| --- | --- |
| Destination | Private R2 bucket with a dedicated restic repository. The account, endpoint, bucket, and repository path are wrapped together in `secrets/wrapped/trust-openbao-r2-repository-r1.json` at the pinned private submodule revision. |
| Encryption | Restic encrypts the repository. Keep its password independently recoverable. |
| Transfer | Stage the Raft snapshot on Trust in bounded memory-backed storage and back it up directly to R2. |
| Authentication | Scoped snapshot access and R2 upload credentials; provisioning and lifecycle TBD. |
| Schedule / retention | Backup at 03:00 and restore at 05:00 Europe/Stockholm. The backup Job applies the [Trust retention policy](installation/trust-openbao-backups.md#restic-repository-maintenance) after successful uploads. |
| Verification | Mark completed snapshots after a successful upload, check restic repository structure after backup, and verify the selected snapshot by restoring it to the rehearsal release. |

Provision job credentials without circular recovery dependencies. R2 restore credentials may differ from upload credentials. Keep public destination/object metadata in the recovery guide; protect actual credentials under the [HMAC wrapping protocol](security/security.md#challenges-derivation-and-wrapped-credentials).

The operator will regularly copy all R2 data to a drive kept offline between runs. Preserve a previous usable copy when refreshing the encrypted repository so deletions in R2 do not erase the offline recovery point.

## Independent recovery material

Use the [YubiKey or offline golden-key path](security/security.md#core-secret-foundation). For wrapped secrets, also recover the encrypted payload, root-key generation, and exact identifier/public protocol parameters. Track revisions and explicitly select recovery records under the [rotation policy](security/rotation-and-rollback.md); strong rollback enforcement is deferred. Preserve any independently trusted freshness metadata if introduced later. The [v1 record and rotation rules](security/security.md#updates-rotation-and-recovery) apply.

| Material | Needed for / independence requirement |
| --- | --- |
| Wrapped R2 repository locator, read-only credential, and restic password | Retrieve snapshots before OpenBao is restored. Keep these records accessible independently of Trust and R2. |
| OpenBao unseal/recovery material and wrapped payload | Access restored data without the original Trust instance or disks. |
| Restic repository password | Recover independently before opening an R2 or offline repository copy. |
| Disk-unlock material | Access surviving or replacement storage without relying on that storage already being unlocked. |
| OpenBao transit key versions and Talos sealed payloads | Restore KMS unlock for Backup, Pi, and Metal; retain every key version needed by surviving disks. |
| [Wrapped Transit test ciphertexts](security/yubikey.md#transit-recovery-checks) | Keep one per required Talos key version in the private records repository, independent of the snapshot being checked. |
| Trust-hosted KMS adapter deployment configuration | Re-establish each endpoint, TLS, and authorization through its Trust service account before dependent nodes unlock. |
| Trust coordinator KMS configuration, wrapped credentials, and sealed disk payloads | Rebuild Trust's independent unlock service without its original coordinator or OpenBao; exact recovery copies/locations and procedure TBD. |
| Talos bootstrap/administration material | Rebuild Trust before its control plane or OpenBao is usable. |
| Helpers, protocol metadata, compatible tools | Obtainable without the failed homelab. |

Wrapped credential records live in the private `homelab-secrets` submodule; coordinator records are also deployed locally under the [storage policy](security/encrypted-record-storage.md). Recreatable coordinator ACME/TLS state is an exception: its ciphertext and archives live only on the coordinator; SD-card loss uses explicit recreation with the preserved Cloudflare credential. Exact mappings for other recovery artifacts remain TBD. Proposed credential lookups belong in [yubikey.md](security/yubikey.md); secret custody and handling in [security.md](security/security.md).

## OpenBao disaster recovery rehearsal

The [daily rehearsal](installation/trust-openbao-backups.md#disaster-recovery-rehearsal-on-trust)
requires a running Trust cluster. It imports a completed R2 snapshot less
than 24 hours old into a second OpenBao release and leaves it sealed.
Keep the release installed. Each restore replaces its disposable Raft
claim. Production has a separate claim and remains online.

On 2026-12-18 the operator matched a fresh rehearsal import to an
independently verified production snapshot. After unsealing with the
original share, the restored `talos-backup` v1 key decrypted the saved
test ciphertext. The operator [resealed the instance and resumed the schedule](installation/trust-openbao-backup-operations.md#reseal-and-resume-the-restore-schedule).
This tested key recovery separately from the daily import and from
[booting Backup through its KMS adapter](installation/03-backup.md#verify-backup-kms-after-trust-recovery).

## Trust restore outline

Recover/verify the [coordinator bootstrap KMS](security/security.md#trust-bootstrap-kms) before Trust system-volume unlock. Router/network, DNS, and public NTP must work independently; Internet is an accepted cold-start dependency. Coordinator-loss recovery and expired-certificate renewal must be tested without OpenBao or workstation-disk plaintext secrets. The [draft KMS recovery gate](security/trust-bootstrap-kms.md#independent-coordinator-loss-recovery-gate) proposes rebuilding from preserved wrapped node-key generations and lists the still-unresolved recovery copies, locations, UUID-change and LUKS-header requirements; it does not establish a working restore procedure.

For an intact coordinator, [check the locked listener](installation/01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener).
Before reinstalling Trust, start with [independent OpenBao recovery](../runbooks/trust-openbao-restore.md#prepare-independent-recovery).
See the [Emergency Recovery Guide's restore outline](emergency-recovery-guide.md#restore-trust-and-openbao).

After restoring OpenBao, verify Transit key versions and KMS adapter
readiness before starting dependent nodes. Check snapshot coverage after
key creation or rotation against `recovery.requiredVersions` in each
[Transit declaration](../secrets/openbao/transit/). [Enroll test ciphertexts](installation/trust-talos-kms.md#preserve-transit-recovery-checks)
on the original instance. During a production restore, decrypt those
records before releasing the Services. The backup receipt alone cannot
establish that the original keys survived. An older snapshot may
lack keys required by newer disks. The [startup dependency](security/security.md#talos-kms-adapter)
must not depend on an encrypted Backup, Pi, or Metal node.

## Wrapped-record backups

Backup storage and procedures for wrapped credential records are deferred until there is material worth backing up. The [Emergency Recovery Guide](emergency-recovery-guide.md) remains a draft; its recovery commands and metadata still need completion and testing.

## Other backup coverage

Garage runs on Backup. An [internal S3 check](installation/03-backup.md#garage-deployment-and-persistence-results)
verified that an object survived pod replacement on the original encrypted
volumes. The operator workstation [verified signed uploads and downloads
over HTTPS](installation/03-backup.md#garage-https-results) with disposable
data. Before relying on Garage, verify each backup client's network path
and restore representative data, including multipart objects. Check for
the [multipart checksum issue](installation/03-backup.md#verify-garage-https)
when using a single GET. Coverage, schedules and retention remain open.
[Rebinding the original Garage volumes](installation/03-backup.md#recover-garage-bindings)
after an OS reinstall requires an intact mirror. Both that procedure and
recovery after losing the mirror remain untested.

Trust's OpenBao Raft snapshots use Cloudflare R2 as described above. Manual pools, cluster state, and supporting hosts still need explicit coverage. The inventory's restore disk does not establish a backup policy.

## Planned work

Required drill scenarios and completion evidence belong in [recovery procedures](security/recovery-procedures.md). Recovery is verified only after successful testing on the required target.

Settle the open decisions above and test independent coordinator recovery.
Complete, test and distribute the recovery guide. See [YubiKey setup](security/security.md#yubikey-configuration-runbook)
and the [runbook index](layout.md#central-runbooks).

## Upstream references

- [OpenBao Raft snapshot API](https://openbao.org/docs/api/system/storage/raft/).
- [OpenBao Raft commands](https://openbao.org/docs/commands/operator/raft/).
- [OpenBao security model](https://openbao.org/docs/internals/security/).
- [OpenBao Raft storage configuration](https://openbao.org/docs/configuration/storage/raft/).
- [Docker tmpfs mounts](https://docs.docker.com/engine/storage/tmpfs/) (including host swap caveats).
