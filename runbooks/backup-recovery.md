# Recover Backup

With the OS intact after a Trust outage, [verify KMS unlock](#verify-backup-kms-after-trust-recovery).
For unknown disks, [identify the pool](#identify-the-existing-zfs-pool)
off the node. **An OS reinstall with retained Garage data remains untested.**
Keep Trust running and preserve both encrypted states and all original keys.

## Verify Backup KMS after Trust recovery

With the original OS mirror intact, verify the [recovered Transit key and
adapter](trust-recovery.md#clean-reinstall-and-openbao-recovery) first. On the
next controlled cold boot, leave the USB installer out, watch the console
and check both system volumes.

```zsh
make -C clusters/backup install-status
```

Expect `STATE: ready (LUKS2)` and `EPHEMERAL: ready (LUKS2)`.
[Diagnose failed unlock](trust-talos-kms.md#verify-the-first-encrypted-backup-boot)
before another boot. Keep the existing identity and etcd.
For an intact installation, continue with the [smoke suite](backup.md#smoke-test-the-running-installation).

## Reinstall the OS

Start with the [configuration and Trust checks](../docs/installation/03-backup.md#review-and-validate-the-config).
Record the [live node ID and volume bindings](backup.md#verify-the-garage-server)
if accessible. Compare with the [original bindings](#original-garage-bindings).

**On a rebuild**, recover the original Talos identity and verify that
the wrapped ZFS key can be read before overwriting the OS.

```zsh
make -C clusters/backup install-config-validate zfs-key-verify
```

Use `backup-talos-bootstrap.json` and `backup-data-zfs-r1.json` in
`secrets/wrapped`. Stop if either is missing or fails verification.
The key check verifies recovery of 32 bytes. Pool unlock is checked
[after boot](../docs/installation/03-backup.md#verify-the-backup-data-mirror-after-reboot). Preserve the
[Garage bindings](#original-garage-bindings) and both
encrypted OpenTofu states. With Backup shut down, disconnect the two data
enclosures for the OS install. Leave the Intenso OS disk connected.

[Write the installer and boot](../docs/installation/03-backup.md#prepare-the-boot-assets)
using the original identity. Bootstrap only for empty etcd when no database
restore is planned. Stop after verifying Kubernetes, before commissioning
any new storage.

## Reuse the existing Backup data mirror

Keep the original Seagates disconnected until the key is back on
encrypted `EPHEMERAL`. Preserve the original pool, both members and all
child datasets. **Never wipe, repartition, initialize or replace them
during an OS rebuild.**

[Install the original ZFS key](../docs/installation/03-backup.md#install-the-backup-zfs-key).
Skip enrollment and pool creation.

### Reconnect the original mirror

Shut Backup down cleanly, reconnect both original enclosures and cold-boot
with Trust available. The [ZFS extension](https://github.com/siderolabs/extensions)
attempts pool import during startup. Check import and key availability
separately before deploying storage consumers.

Run `make -C clusters/backup storage-inventory`. Check the
[enclosure identities](../docs/inventory.md#disk-identities)
and [automatic import and unlock](../docs/installation/03-backup.md#verify-the-backup-data-mirror-after-reboot).
During recovery, expect the existing pool and its partitions.

## Restore infrastructure and workloads

Backup already has a [wrapped state key](../secrets/yubikey.md#opentofu-state-keys).
On rebuild, recover the latest encrypted `backup-infrastructure.tfstate`
and its matching key.
If either is missing, stop. To check the key or resume interrupted enrollment
after the record was written, run `make -C clusters/backup tofu-key-verify`.

Open a [Backup admin shell](backup.md#open-an-admin-shell).
[Plan, apply and verify infrastructure](../docs/installation/03-backup.md#plan-and-apply-backup-infrastructure)
against the rebuilt API. Stop on unexpected replacements or deletions.

On a rebuild, recover `backup-workload.tfstate` and its
[wrapped key](../secrets/yubikey.md#opentofu-state-keys). Check the key
with `make -C clusters/backup tofu-workload-key-verify`. Restore [OpenBao](trust-openbao-restore.md)
after data loss and [recover the original Garage volumes](#recover-garage-bindings)
before starting Garage. Stop if existing state, keys or bindings are missing.

### Recover Garage bindings

**Untested after loss of Kubernetes state.** Keep Garage stopped. With
`backup-data` unlocked and ZFS LocalPV running, match both datasets to
the [recorded PV names and CSI handles](#original-garage-bindings).
Recreate only missing OpenEBS `ZFSVolume` and retained PV objects for those
datasets. Pre-bind the `garage-meta` and `garage-data` claims in the
`garage` namespace to their respective original PVs.

Confirm both claims are bound and reconcile them with the recovered
OpenTofu workload state. Stop if either dataset is uncertain or the plan
would provision fresh storage. Empty metadata can create a different
Garage node. After restart,
[verify the original node ID and data](backup.md#verify-the-garage-server).

[Check the Backup issuer and readers](../docs/installation/03-backup.md#enroll-backups-public-signing-keys)
and verify the original Garage credentials in Trust. Skip seeding.
[Review the workload plan](../docs/installation/03-backup.md#deploy-backup-workloads)
and verify the applications after applying.

### Original Garage bindings

Compare the live node ID with
`f09fdf5041f6e580fb6a991afcbf305db9226ad2e089e4b0e3b5b05676246128`.
The initial layout was version 1 in `dc1` with 5.0 TiB usable capacity.
Use the latest confirmed settings after any [expansion](backup.md#growing-garage-storage).

Use these bindings when checking recovery. Each PV name equals its
`zfs.csi.openebs.io` volume handle. Both PVs have reclaim policy `Retain`.

| Claim | PV name and CSI handle | Mounted ZFS dataset | Quota |
| --- | --- | --- | ---: |
| `garage-meta` | `pvc-64780596-17e5-4b32-bd0f-cd5e3525ed31` | `backup-data/pvc-64780596-17e5-4b32-bd0f-cd5e3525ed31` | 64 GiB |
| `garage-data` | `pvc-49221ec8-d481-4e1b-8408-ce4ac64c87e6` | `backup-data/pvc-49221ec8-d481-4e1b-8408-ce4ac64c87e6` | 5 TiB |

Check both datasets for `encryptionroot=backup-data`, `encryption=aes-256-gcm`,
`keystatus=available` and `compression=lz4`. The original `reservation`,
`refreservation` and `refquota` were `none`.

## Identify the existing ZFS pool

For disks of unknown provenance, keep them off the ZFS-enabled Backup
node. With automatic import disabled on a Linux workstation running
OpenZFS, attach only the two verified Seagate enclosures. This scan
lists candidate pools without importing them.

```zsh
sudo zpool import \
  -d /dev/disk/by-id/usb-Seagate_Expansion_HDD_00000000NAC6HP6W-0:0-part1 \
  -d /dev/disk/by-id/usb-Seagate_Expansion_SW_00000000NAC85XEH-0:0-part1
```

A missing result does not prove that the disks are blank. Preserve any
pool until its identity and disposition are known. For the original
`backup-data` mirror, [follow the recovery path](#reuse-the-existing-backup-data-mirror).
