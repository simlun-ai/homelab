# Backup Talos and storage rollout

Archived on 2026-12-20 from the [Backup runbook at `d032f14`](https://github.com/simlun-ai/homelab/blob/d032f14b4fb72985829d33939a47295e5bfc4b2c/docs/installation/03-backup.md).
These excerpts describe the original installation, including the disposal
of the previous disk contents. **Do not run the archived commands.** The
Seagates now contain the encrypted `backup-data` mirror. Use the
[current runbook](../../../../docs/installation/03-backup.md) for recovery.

## First encrypted boot

| Check | Status |
| --- | --- |
| Hardware discovery | [Verified in maintenance mode](../../../../docs/inventory.md#backup). |
| Trust KMS deployment | [Adapter](../../../../docs/installation/trust-talos-kms.md#deploy-the-adapter) deployed and encrypted workload state published. |
| Public Talos config | Strict metal-mode validation passed and Talos accepted the configuration. |
| Factory ISO and installer | ISO downloaded and checksum recorded. Installer pinned by amd64 manifest digest. |
| Wrapped Talos identity and production config | Identity wrapped and recovered with the YubiKey. Strict validation passed. Ciphertext published at private commit `ccaa18e` and [pinned in homelab](https://github.com/simlun-ai/homelab/commit/4a52fe8). |
| Installation and first encrypted cold boot | Verified 2026-11-28 using boot assets from [`4d4754f`](https://github.com/simlun-ai/homelab/commit/4d4754f5a5028fb65c1b1c20892b0be3166b30c4). After a clean ACPI shutdown, `backup-cp1` booted in UEFI mode with the installer USB removed. `make -C clusters/backup install-status` reached `10.10.0.15` and reported `STATE: ready (LUKS2)` and `EPHEMERAL: ready (LUKS2)` with Trust KMS configured for both. |

## KMS unlock after Trust recovery

**Result (2026-12-11):** After the operator cold-booted `backup-cp1`,
`make -C clusters/backup install-status` completed using the pinned
`talosctl` v1.14.5 and reported `STATE: ready (LUKS2)` and
`EPHEMERAL: ready (LUKS2)`. Both system volumes unlocked through the
recovered Trust KMS adapter.

**Result (2026-12-11):** All six checks passed on the post-recovery boot.
The authenticated hardware UUID, running Talos version, and boot schematic
matched the install record. The OS RAID1 mirror was healthy, and both
encrypted system volumes were ready.

## Kubernetes bootstrap

**Result (2026-12-11):** Talos accepted bootstrap for `backup-cp1`. The
health check completed successfully after etcd, the control plane, the node,
kube-proxy, and CoreDNS came online. Talos also confirmed node schedulability.

## Original data disks and one-time wipe

**Result (2026-12-11):** Both assigned Seagate disks matched the inventory
and reported 8,001,563,221,504 bytes each. Both first partitions had a ZFS
signature with label `aa02abdcc641df36`. Talos listed only the schematic
extension status. The [original running schematic](../../../../clusters/backup/talos/backup-cp1.schematic.yaml)
omits the ZFS extension.

The operator confirmed on 2026-12-11 that the existing contents of both
assigned Seagates can be discarded. Keep both enclosures connected to
`backup-cp1` throughout the operation. From the operator workstation on the
Backup LAN, run the manual wipe and then inspect the live inventory. Touch
the YubiKey for the wipe. The inventory also prompts outside a Backup session.

```zsh
make -C clusters/backup storage-wipe &&
  make -C clusters/backup storage-inventory
```

The wipe verifies Backup's UUID, both exact Seagate links, and capacities
before resolving live disk and partition names. It calls Talos's authenticated
`wipe disk --method=FAST` on their partitions first, then on the whole
disks. Talos checks that the targets are unused. The inventory should show
the two assigned disks with no detected signatures or child partitions.
If the wipe is interrupted, check the inventory before retrying.
[Talos v1.14.5 storage API](https://github.com/siderolabs/talos/blob/v1.14.5/internal/app/storaged/server.go)

**Result (2026-12-12):** The authenticated wipe cleared the partition and
whole-disk signatures on both assigned Seagates. The follow-up Talos
inventory showed both 8 TB disks with empty signature fields and no child
partitions.

## Upgrade to the ZFS-enabled image

The [ZFS schematic](../../../../clusters/backup/talos/backup-cp1-zfs.schematic.yaml)
keeps the early address and Intenso USB storage quirk and adds
`siderolabs/zfs`. Keep Trust's adapter and its OpenBao backend available
during the reboot. From the operator workstation, install the pinned
v1.14.8 client with `make -C clusters/backup tools` and reconcile the
[full Talos configuration](../../../../docs/installation/03-backup.md#reconcile-the-running-talos-configuration),
including the ZFS module. Then run the shared upgrade and check Kubernetes health.

```zsh
make -C clusters/backup upgrade TALOS_VERSION=v1.14.8 &&
  make -C clusters/backup cluster-health
```

Touch the YubiKey when prompted. The upgrade verifies the running schematic,
ZFS extension, healthy OS mirror, and encrypted system volumes. Review the
generated `talos/release.json` diff after verification. Commissioning the
encrypted pool follows this checkpoint.

**Result (2026-12-12):** Backup booted v1.14.8 with the ZFS schematic
after the upgrade client reconnected. The upgrade verified the extension,
OS RAID1 mirror, and both encrypted system volumes. All Kubernetes health
checks passed. The verified image is recorded in
[`talos/release.json`](../../../../clusters/backup/talos/release.json). The install
and validation targets include the ZFS kernel module configuration.

### Recover a boot waiting on the ZFS service

The v1.14.8 [ZFS service](https://github.com/siderolabs/extensions/blob/v1.14.8/storage/zfs/zfs-service.yaml)
waits for `/dev/zfs`. On 2026-12-12, Backup reached
`startAllServices` and waited for `ext-zfs-service` before eventually
completing boot. If the machine configuration lacks the ZFS module
document, [preview the full configuration](../../../../docs/installation/03-backup.md#reconcile-the-running-talos-configuration)
and review all differences before applying without a reboot.

```zsh
make -C clusters/backup config-apply &&
  make -C clusters/backup cluster-health
```

Once cluster health passes, check whether the original upgrade recorded
`talos/release.json`. If it exited early, rerun the shared upgrade command
to verify the running image and record it. If the client cannot reach the
Talos API, capture the console and command output before another reboot.

**Result (2026-12-13):** Talos reported that the module patch matched the
running configuration. All seven Backup smoke checks passed, including the
live ZFS kernel module.

## Key delivery and mirror commissioning

**Result (2026-12-13):** The receiver verified the installed key matched
the wrapped record and was root-owned with mode `0600` on encrypted
`EPHEMERAL`. The helper deleted the temporary namespace.

**Result (2026-12-13)** The target verified `backup-data` was online on both
Seagates with its encryption key available. All eight Backup smoke checks
passed on the same boot.

**Result (2026-12-13)** Talos verified a fresh boot of `backup-cp1`. All
eight smoke checks passed on that boot. The OS RAID1 mirror was healthy,
`STATE` and `EPHEMERAL` were ready with LUKS2, and `backup-data` imported
with its key available automatically.

## Configuration and admin sessions

The operator applied the rendered configuration on `backup-cp1`. The
post-apply check confirmed the installer configuration and scheduling
matched the repository. The Talos health check passed, including
Kubernetes readiness and node schedulability.

**Verified on 2026-12-16.** Backup first issued one-hour Kubernetes admin
certificates, then switched to eight hours. Both previews showed only
`cluster.adminKubeconfig.certLifetime`. After each no-reboot apply,
the live configuration matched the repository and all 16 smoke checks
passed. The latest run verified eight hours on a freshly issued certificate.

**Verified 2026-12-16.** Both native commands reached `backup-cp1` in
Bash and 16/16 smoke checks passed. The shared `kubectl` Make target
also reached `backup-cp1`. After exit, the temporary directory was gone
and standalone access required a new YubiKey touch.
