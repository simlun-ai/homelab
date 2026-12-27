# YubiKey use and recovery

Run [`make -C secrets list`](README.md) from the repository root to see
which store owns a credential. A listing alone cannot verify recovery.

For a wrapped record, the [manifest](manifest.json) gives the identifier
and file. Use a [configured YubiKey](../docs/security/yubikey.md) with the
matching ciphertext. For an OpenBao entry, follow the recovery method in
its [declaration](openbao/). Once OpenBao is unsealed, workloads can read
their secrets without a YubiKey touch for each request.

## Starting Trust

Trust must be able to boot while OpenBao is down. Keep the
[private records checkout](../docs/security/encrypted-record-storage.md#checkout-and-updates)
and a working YubiKey available independently of Trust and GitHub.

Use the [shared SSH identity](../runbooks/coordinator-ssh-key.md) through
the local agent to manage the coordinator. Each host has a separate
[console password](../runbooks/coordinator-passwords.md). Access has been
verified on `ups-aux`.

[Authorize TLS](../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
before [opening the boot window](../runbooks/trust.md#console-and-boot-verification)
with the existing node key. Only the coordinator stores its
[wrapped ACME state and archives](../docs/security/encrypted-record-storage.md#acme-state-replacement).
The [ACME profile](../scripts/trust_kms_acme_profile.py) defines the local
identifier and path for each environment. If the state is lost,
[recreate the TLS identity](../runbooks/trust-kms-cloudflare.md#replace-a-lost-production-identity)
with the independently preserved Cloudflare token. Preserve the original
node key to unlock existing disks.

## Cluster administration and storage

A touch recovers a cluster's Talos bootstrap bundle. The workstation
issues a Talos admin client and fetches a Kubernetes admin certificate.
Both expire after eight hours.
An [admin session](../docs/security/security.md#interactive-admin-sessions)
reuses those clients for one cluster. Use separate terminals for Trust and
Backup, or a regular shell for commands spanning both. State and ZFS keys
still require separate touches.

To unlock a surviving ZFS mirror, recover the original key for its
encryption root. The Garage datasets inherit encryption from
the Backup pool. See [Trust key delivery](../docs/installation/02-trust.md#install-the-trust-zfs-key-on-the-pi)
and [Backup key delivery](../docs/installation/03-backup.md#install-the-backup-zfs-key).
Pool preparation and repair remain manual.

## OpenTofu state keys

Trust and Backup each use separate wrapped keys for their infrastructure
and workload roots. Restore the encrypted state together with its matching
key generation. Never enroll a replacement key to open existing state.
[Choose the affected root](../runbooks/opentofu.md#choose-the-state-and-key)
to verify its key or [recover state](../runbooks/opentofu.md#recover-state).

## OpenBao recovery

Keep the snapshot repository locator, read-only R2 credential and restic
password available without OpenBao. The [backup job](../runbooks/trust-openbao-backup-operations.md)
uses a separate writer. After a [Raft restore](../runbooks/trust-openbao-restore.md),
[unseal](../runbooks/trust-openbao-initialize.md#unseal-and-verify)
with the original Shamir share. Unsealing grants no administrative access.
The [bootstrap token](../docs/security/openbao-unseal.md#manual-root-token-use)
is wrapped separately.

Once OpenBao is unsealed, workloads use [scoped access](../runbooks/workload-secrets.md).
The [certificate factory](../docs/clusters.md#certificate-factory) publishes
selected certificates through OpenBao. Trust cert-manager uses its own
[DNS credential](../runbooks/trust-cert-manager.md), separate from
the coordinator's.

## Transit recovery checks

Backup depends on the [Trust-hosted KMS adapter](../runbooks/talos-kms-adapter.md).
The adapter authenticates to OpenBao with its service account during boot.
The YubiKey authorizes manual setup and recovery.

For each [required Transit version](README.md#transit-keys),
[enroll a test ciphertext](../runbooks/talos-kms-adapter.md#preserve-transit-recovery-checks)
and keep its wrapped record independent of the snapshot. The original key
versions must survive in the Raft backup. Use the ciphertext to verify
decryption after restore, then check adapter readiness before booting
dependent nodes.

## Bootstrap coverage still to resolve

- Provide [recovery administration](../docs/security/openbao-unseal.md#recovery-administration)
  [independently of the initial OpenBao root token][recovery-work].
- Plan [state storage and key recovery](../.worklog/todo/2-nice-to-have/settle-deployment-conventions.md) and KMS endpoint TLS for
  [Pi](../.worklog/todo/1-planned/prepare-pi-bootstrap.md) and [Metal](../.worklog/todo/3-deferred/prepare-metal-bootstrap.md).
  Their [Piraeus storage](../docs/layout.md#provisioning-and-storage-ownership)
  also needs an [encryption key delivery procedure](../.worklog/todo/1-planned/design-piraeus-storage.md).
- Define [UPS shutdown](../docs/layout.md#ups-shutdown-coordinators) service credentials
  separately from administrator access for [each coordinator](../docs/clusters.md#ups-coordination).
- [YubiKey programming access codes][recovery-work] remain [deferred](../docs/future.md).

[recovery-work]: ../.worklog/todo/1-planned/prepare-independent-recovery.md
