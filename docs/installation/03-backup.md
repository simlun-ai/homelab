# 03 - Backup

The first milestone was a cold boot of `backup-cp1` with encrypted `STATE` and
`EPHEMERAL` unlocked through [Trust's KMS adapter](trust-talos-kms.md).
The [post-recovery KMS check](#verify-backup-kms-after-trust-recovery) passed.
Kubernetes is bootstrapped and healthy. The [encrypted data mirror](#create-the-encrypted-backup-data-mirror)
is online and unlocked. A [controlled reboot](#verify-the-backup-data-mirror-after-reboot)
verified automatic pool import and key availability.
[Garage serves internal S3](#garage-deployment-and-persistence-results).
[Signed S3 transfers over HTTPS](#garage-https-results) passed from the operator workstation.
[Backup Headlamp](#backup-headlamp-results) serves HTTPS through Traefik.
The operator verified the certificate and signed in with the viewer token.
[Local cert-manager](#install-and-verify-backup-cert-manager) issued the
serving certificate for [Metrics Server](#install-and-verify-backup-metrics-server).
The operator verified node CPU and memory usage in Headlamp.

## Open an admin shell

For repeated commands on a running Backup cluster, use the Linux
operator workstation with the wrapped identity checked out. Run these
commands directly in a terminal from the repository root.

```zsh
make python-tools
make -C clusters/backup tools
make -C clusters/backup admin-session
```

Touch the YubiKey once. When the prompt shows `[backup,7h59m]` or a
similar countdown, check the selected node and run the smoke suite.

```sh
kubectl get nodes
talosctl version
make -C clusters/backup smoke-test
```

Expect `backup-cp1` and no further touches for these commands. Use a
separate terminal for another cluster. Type `exit` to remove this session's
credentials. Your shell's normal history settings apply.
See [interactive admin sessions](../security/security.md#interactive-admin-sessions)
for Bash and Zsh selection, expiry and separate authorization.

**Verified 2026-12-16.** Both native commands reached `backup-cp1` in
Bash and 16/16 smoke checks passed. The shared `kubectl` Make target
also reached `backup-cp1`. After exit, the temporary directory was gone
and standalone access required a new YubiKey touch.

## Review and validate the config

The [rendered bundle](../../clusters/backup/talos/rendered/backup-cp1.yaml) uses the two
exact OS disk links in the [Backup inventory](../inventory.md#backup) as RAID1
members and targets the named array for installation. Review the live Talos
disk identities against the bundle before installing. The two Seagate drives
are reserved for the manually managed data mirror.

Edit the native [patch sources](../../clusters/backup/talos/patches/), run
`make -C clusters/backup render`, and commit the regenerated bundle with
the sources. `make -C clusters/backup check-rendered` verifies that the
bundle matches the patches.

From the operator workstation, install Backup's checksum-verified
`talosctl` and `kubectl`, then validate the configuration offline:

```sh
make -C clusters/backup tools
make -C clusters/backup validate
```

Validation uses disposable credentials in a pipe and checks the rendered bundle
with its pinned installer reference. The planned single-node Kubernetes API
endpoint is `https://10.10.0.15:6443`.

## Prepare the boot assets

Use the public [maintenance schematic](../../clusters/backup/talos/backup-cp1.schematic.yaml)
for the amd64 ISO and its matching installer artifact. It configures static networking
before Talos opens `STATE`. Early DNS uses the gateway, and Talos defaults to
`time.cloudflare.com` for time synchronization.

When updating Backup's maintenance boot assets, use Make to register the
public YAML and verify the amd64 installer manifest at the `versions.yaml`
pin. Commit the regenerated `.id` and `.amd64.image` files and refresh the
[ISO checksum](../../clusters/backup/talos/backup-cp1.schematic.amd64.iso.sha256).
Backup pins v1.14.8 for the maintenance ISO and workstation client. The
full install config reads its installer version and digest from the last
verified boot in [`talos/release.json`](../../clusters/backup/talos/release.json).
The upgrade target refreshes that record after verification.

```sh
make -C clusters/backup installer-image SCHEMATIC=talos/backup-cp1.schematic.yaml
```

From the repository root, write the pinned ISO to an unmounted installer USB
disk. Replace `/dev/sda` with the selected whole USB disk.

```sh
make -C clusters/backup iso-write DEVICE=/dev/sda
```

The target uses Backup's schematic ID and Talos version pin. It writes
`clusters/backup/boot/metal-amd64.iso` after verifying its SHA-256, or
reuses the local ISO if it already matches. It then uses `sudo` to clear
existing disk signatures, overwrite the USB and verify the bytes read back.
Use `make -C clusters/backup iso` for download and checksum verification alone.

The checksum was computed from the downloaded Factory ISO. Both the ISO and
the pinned amd64 installer contain the early `ip=` argument and the
[USB storage quirk for the Intenso SSD](../inventory.md#backup). Talos pulls
that installer during installation.
On subsequent boots, Talos loads the installed boot image from disk.

## Enroll and validate the Backup identity

On the workstation, initialize and update the private `secrets/wrapped`
submodule, then prepare the pinned workstation Python environment:

```sh
make python-tools
make -C clusters/backup secrets-init
```

Touch the YubiKey when prompted. The target generates the Backup Talos
authority once and wraps it as `secrets/wrapped/backup-talos-bootstrap.json`
under `homelab/v1/backup/talos/bootstrap/r1`. If the record already exists,
continue with validation using that record. Publish the ciphertext in the
private submodule and commit its updated pointer before installing.

```sh
make -C clusters/backup install-config-validate
```

This recovers the same identity with the YubiKey and validates the complete
machine config offline. It keeps the recovered identity and the assembled
config in memory. Expect native strict metal validation to pass.

## First encrypted boot

1. Boot the verified Factory ISO from USB in UEFI mode. Wait for maintenance mode at
   `10.10.0.15` and keep the console visible.
2. From the workstation, run `make -C clusters/backup install-config-apply`
   only when ready to write the two assigned OS disks. The helper recovers
   and validates the same in-memory config, checks the maintenance UUID
   against the verified value from hardware discovery, and verifies both RAID members by their
   exact disk links before sending the config.
3. Watch the console for installation completion. If the apply is interrupted,
   check the console before retrying. Remove the USB stick and cold-boot from
   the installed mirror once installation completes.
4. Check the console for static addressing, DNS, time sync, and KMS unlock.
   From the workstation, run `make -C clusters/backup install-status` with the
   YubiKey. It issues a fresh in-memory Talos client and verifies that
   `STATE` and `EPHEMERAL` are both `ready` with LUKS2 reported.
   Record the outcome here.

| Check | Status |
| --- | --- |
| Hardware discovery | [Verified in maintenance mode](../inventory.md#backup). |
| Trust KMS deployment | [Adapter](trust-talos-kms.md#deploy-the-adapter) deployed and encrypted workload state published. |
| Public Talos config | Strict metal-mode validation passed and Talos accepted the configuration. |
| Factory ISO and installer | ISO downloaded and checksum recorded. Installer pinned by amd64 manifest digest. |
| Wrapped Talos identity and production config | Identity wrapped and recovered with the YubiKey. Strict validation passed. Ciphertext published at private commit `ccaa18e` and [pinned in homelab](https://github.com/simlun-ai/homelab/commit/4a52fe8). |
| Installation and first encrypted cold boot | Verified 2026-11-28 using boot assets from [`4d4754f`](https://github.com/simlun-ai/homelab/commit/4d4754f5a5028fb65c1b1c20892b0be3166b30c4). After a clean ACPI shutdown, `backup-cp1` booted in UEFI mode with the installer USB removed. `make -C clusters/backup install-status` reached `10.10.0.15` and reported `STATE: ready (LUKS2)` and `EPHEMERAL: ready (LUKS2)` with Trust KMS configured for both. |

## Verify Backup KMS after Trust recovery

The [Trust recovery exercise](02-trust.md#clean-reinstall-and-openbao-recovery)
verified Transit v1 and the live adapter endpoint. At the next controlled
cold boot of `backup-cp1`, boot from the installed mirror with the installer
USB removed. Check the console for KMS unlock, then run:

```sh
make -C clusters/backup install-status
```

Expect `STATE: ready (LUKS2)` and `EPHEMERAL: ready (LUKS2)`. Record the
result before proceeding to Kubernetes bootstrap.

**Result (2026-12-11):** After the operator cold-booted `backup-cp1`,
`make -C clusters/backup install-status` completed using the pinned
`talosctl` v1.14.5 and reported `STATE: ready (LUKS2)` and
`EPHEMERAL: ready (LUKS2)`. Both system volumes unlocked through the
recovered Trust KMS adapter.

## Smoke test the running installation

From the operator workstation on the Backup LAN, use the [scoped Talos
client](#review-and-validate-the-config) and the [workstation Python environment and wrapped
Backup identity](#enroll-and-validate-the-backup-identity). The suite reuses
an active Backup session. Otherwise, touch the YubiKey when prompted.

| When to run | Command | Coverage |
| --- | --- | --- |
| After the infrastructure root is ready | `make -C clusters/backup smoke-test-infrastructure` | 17 checks covering Talos, Kubernetes, encrypted storage, LocalPV, MetalLB, Traefik, ESO, cert-manager and Metrics Server. |
| After the workload root is ready | `make -C clusters/backup smoke-test-workload` | 17 checks covering OpenBao readers, secret delivery, Garage, Headlamp and viewer access to metrics. |
| Routine verification | `make -C clusters/backup smoke-test` | All 34 checks in one session with one summary. |

Each read-only check reports pass or fail. A failure returns a nonzero exit
status. Both Garage and Headlamp must be deployed for the workload suite.

**Result (2026-12-11):** All six checks passed on the post-recovery boot.
The authenticated hardware UUID, running Talos version, and boot schematic
matched the install record. The OS RAID1 mirror was healthy, and both
encrypted system volumes were ready.

## Inspect ZFS storage

Run the read-only report from the operator workstation. Outside a Backup
admin session, touch the YubiKey for the Talos identity.

```zsh
make -C clusters/backup zfs-status
```

This uses the [same report as Trust](02-trust.md#inspect-zfs-storage) and
queries all imported pools on Backup. It prints raw OpenZFS output first,
then summarizes pool health and capacity, filesystems, volumes, and snapshots.

## Bootstrap Kubernetes

On the operator workstation, run the bootstrap target once for a fresh
Backup installation with empty etcd. Use the existing wrapped Backup
identity and touch the YubiKey when prompted. The target verifies the
enrolled hardware UUID at `10.10.0.15` before requesting bootstrap.

```sh
make -C clusters/backup bootstrap
```

After Talos accepts the request, run the read-only health check. If the
bootstrap command timed out or was interrupted, use this check to determine
whether Kubernetes came up before considering another bootstrap attempt.

```sh
make -C clusters/backup cluster-health
```

Talos checks etcd and Kubernetes readiness for up to five minutes. Record
the result before commissioning the encrypted data mirror.

**Result (2026-12-11):** Talos accepted bootstrap for `backup-cp1`. The
health check completed successfully after etcd, the control plane, the node,
kube-proxy, and CoreDNS came online. Talos also confirmed node schedulability.

## Inventory the data disks

From the operator workstation on the Backup LAN, run the read-only inventory
and touch the YubiKey when prompted.

```sh
make -C clusters/backup storage-inventory
```

Match the two 8 TB Seagate enclosures by their [stable links and exact
capacities](../inventory.md#disk-identities). Use the discovered volumes to
identify any existing partitions or signatures before deciding how to
prepare the disks. Check the running extensions for ZFS.

**Result (2026-12-11):** Both assigned Seagate disks matched the inventory
and reported 8,001,563,221,504 bytes each. Both first partitions had a ZFS
signature with label `aa02abdcc641df36`. Talos listed only the schematic
extension status. The [original running schematic](../../clusters/backup/talos/backup-cp1.schematic.yaml)
omits the ZFS extension.

## Identify the existing ZFS pool

Attach only the two Seagate enclosures to a Linux workstation with OpenZFS
and automatic pool import disabled. Scan the two member partitions by
stable ID. This invocation lists matching pools, member layout, and status
without importing a pool.

```zsh
sudo zpool import \
  -d /dev/disk/by-id/usb-Seagate_Expansion_HDD_00000000NAC6HP6W-0:0-part1 \
  -d /dev/disk/by-id/usb-Seagate_Expansion_SW_00000000NAC85XEH-0:0-part1
```

Use this scan when the disposition of the disks is unknown. Keep any disks
that need inspection detached from Backup while testing a ZFS-enabled
installer. [Talos's ZFS extension](https://github.com/siderolabs/extensions)
includes a service that imports available pools at startup.

## Clear the old data disk signatures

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

## Boot the ZFS-enabled image

The [ZFS schematic](../../clusters/backup/talos/backup-cp1-zfs.schematic.yaml)
keeps the early address and Intenso USB storage quirk and adds
`siderolabs/zfs`. Keep Trust's adapter and its OpenBao backend available
during the reboot. From the operator workstation, install the pinned
v1.14.8 client with `make -C clusters/backup tools` and reconcile the
[full Talos configuration](#reconcile-the-running-talos-configuration),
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
[`talos/release.json`](../../clusters/backup/talos/release.json). The install
and validation targets include the ZFS kernel module configuration.

### Recover a boot waiting on the ZFS service

The v1.14.8 [ZFS service](https://github.com/siderolabs/extensions/blob/v1.14.8/storage/zfs/zfs-service.yaml)
waits for `/dev/zfs`. On 2026-12-12, Backup reached
`startAllServices` and waited for `ext-zfs-service` before eventually
completing boot. If the machine configuration lacks the ZFS module
document, [preview the full configuration](#reconcile-the-running-talos-configuration)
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

## Enroll the Backup ZFS key

The planned `backup-data` mirror uses one raw 32-byte key for its encrypted
root dataset, following Trust's key enrollment workflow. [OpenZFS key format](https://openzfs.github.io/openzfs-docs/man/master/7/zfsprops.7.html#keyformat)

On the operator workstation, prepare the [private wrapped-record checkout](../security/encrypted-record-storage.md)
on its up-to-date `main` branch. Run enrollment from the homelab root.

```zsh
make -C clusters/backup zfs-key-enroll
```

Touch the YubiKey when prompted for wrapping and for independent recovery.
The helper compares the recovered bytes with the generated key in memory
and writes the wrapped record to `secrets/wrapped/backup-data-zfs-r1.json`.
If the record already exists or enrollment was interrupted after writing
it, recover the same record with `make -C clusters/backup zfs-key-verify`.
Commit and push the private record and update the parent pointer before
delivering the key to Backup.

## Install the Backup ZFS key

With `backup-cp1` ready and the wrapped record available at the parent pin,
run this from the operator workstation.

```zsh
make -C clusters/backup tools &&
  make -C clusters/backup zfs-key-install
```

Outside a Backup admin session, touch the YubiKey for the Talos identity.
The helper checks the live hardware UUID even inside a session. Always
authorize recovery of the enrolled ZFS key separately.
The same helper used by Trust runs a temporary receiver pod on
`backup-cp1` with access to `/var/lib/backup-zfs/keys`. Before recovering
the key, it checks that the directory is on encrypted `EPHEMERAL`. The key
travels over authenticated Kubernetes exec stdin. The receiver verifies
`data.key` is root-owned, mode `0600`, and matches the wrapped key. The
helper deletes the temporary namespace when it finishes.
[Kubernetes exec reference](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_exec/)

Expect `PASS: root-only ZFS key verified on encrypted EPHEMERAL.` and
namespace deletion. After an interruption, inspect the temporary
`backup-zfs-key-*` namespace. Repeating the target verifies the existing
file against the wrapped key.

**Result (2026-12-13):** The receiver verified the installed key matched
the wrapped record and was root-owned with mode `0600` on encrypted
`EPHEMERAL`. The helper deleted the temporary namespace.

## Create the encrypted Backup data mirror

Use this manual target once for initial creation, after both assigned
Seagates have been cleared and the ZFS key has been installed. Leave both
enclosures connected throughout. From the operator workstation on the
Backup LAN, run the target and touch the YubiKey for the Talos identity.

```zsh
make -C clusters/backup zfs-pool-create
```

The target verifies Backup's UUID, both exact USB links and capacities,
and the absence of signatures or child partitions. An authenticated Talos
debug container rechecks the live disk mappings and the installed key
before running OpenZFS. It creates one `ashift=12` mirror with an
`aes-256-gcm` encryption root, `mountpoint=none`, and the local raw key.
The target verifies both members are online without errors and the key is
available. [OpenZFS pool creation](https://openzfs.github.io/openzfs-docs/man/8/zpool-create.8.html)

After creation, inspect [ZFS status](#inspect-zfs-storage). If creation
was interrupted, also inspect `storage-inventory` before retrying.
Existing disks after an OS reinstall
need the original pool imported and unlocked with the original wrapped key.
[Verify pool import and key availability after reboot](#verify-the-backup-data-mirror-after-reboot).

**Result (2026-12-13)** The target verified `backup-data` was online on both
Seagates with its encryption key available. All eight Backup smoke checks
passed on the same boot.

## Verify the Backup data mirror after reboot

Keep the [Trust-hosted KMS adapter](trust-talos-kms.md) and its unsealed
OpenBao backend available. Leave both Seagate enclosures connected and keep
the Backup console visible. Run these targets from the operator workstation.
Outside a Backup admin session, each requests a YubiKey touch.

```zsh
make -C clusters/backup reboot &&
  make -C clusters/backup install-status zfs-status
```

The reboot target checks the enrolled node and asks Talos to power-cycle
through firmware and wait for a fresh boot. Check that `install-status`
reports both encrypted system volumes ready. In the ZFS report, confirm
`backup-data` and both mirror members are online and the pool key is
available. If the pool or key check fails, capture the result before
any manual import or unlock. A lost connection can leave the reboot in
progress. Check the console before issuing another reboot request.
[Talos reboot tracking](https://github.com/siderolabs/talos/blob/v1.14.8/cmd/talosctl/cmd/talos/reboot.go)

**Result (2026-12-13)** Talos verified a fresh boot of `backup-cp1`. All
eight smoke checks passed on that boot. The OS RAID1 mirror was healthy,
`STATE` and `EPHEMERAL` were ready with LUKS2, and `backup-data` imported
with its key available automatically.

## Garage storage design

Backup uses the same OpenEBS ZFS LocalPV release
and Talos integration as Trust, scoped to `backup-cp1`. The non-default
[`backup-zfs-retain` StorageClass](../../clusters/backup/tofu/zfs-localpv.tf)
uses `poolname=backup-data`, `fstype=zfs`, `compression=lz4`,
`WaitForFirstConsumer`, and `Retain`. LocalPV provisioned
a child ZFS filesystem per claim, each inheriting encryption
from `backup-data`. Pool creation and repair remain manual.
[OpenEBS StorageClass parameters](https://openebs.io/docs/user-guides/local-storage-user-guide/local-pv-zfs/configuration/zfs-storageclass-parameters)

The [Backup workload root](../../clusters/backup/tofu-workload/garage.tf)
owns two standalone `ReadWriteOnce` claims and passes their names to Helm.
Each can grow independently. OpenTofu sets `wait_until_bound = false` on
both claims so Helm can create the pod that triggers [volume binding](https://kubernetes.io/docs/concepts/storage/storage-classes/#volume-binding-mode).
Both claims can be Pending until Kubernetes schedules that pod.

| Claim | Mount in Garage | Initial request | Contents |
| --- | --- | ---: | --- |
| `garage-meta` | `/mnt/meta` | `64Gi` | Node identity, bucket and key metadata, and the object index |
| `garage-data` | `/mnt/data` | `5Ti` | Object blocks |

Keep at least 20% headroom on `backup-data` when sizing Garage. On 2026-12-18
the [ZFS report](#inspect-zfs-storage) showed 7.14 TiB available on the
dataset. Budgeting both requests in full leaves 2.08 TiB (29.1%) of that
space. Both [bound claims](#garage-deployment-and-persistence-results)
use quotas without reservations. Account for other pool usage before
increasing either quota.

Count metadata snapshots when sizing the metadata claim if snapshots are
enabled. Base the Garage node layout on the space available to the data
claim. Garage recommends fast metadata storage. This layout puts both
datasets on the same node and HDD mirror. The persistence test did not
measure metadata performance under a backup workload.
[Garage v2.4.1 storage settings](https://github.com/deuxfleurs-org/garage/blob/v2.4.1/doc/book/reference-manual/configuration.md#metadata_dir-metadata_dir)

Scaling down or uninstalling the Garage release leaves both claims in place.
OpenTofu's `prevent_destroy` guards each PVC while its resource block remains
in the configuration. Preserve those blocks and the namespace. If a PVC
is deleted, the StorageClass reclaim policy
retains the PV and its dataset for manual recovery. Record
the claim, PV, CSI volume handle, and backing dataset for each mount. Use
those records to recover and bind the original datasets before starting a
replacement Garage instance. Stop if a previously used claim is missing
or points at a fresh dataset. Starting with empty metadata can initialize
a different Garage node.
[PersistentVolume reclaim policy](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#retain)

Follow the [server checks](#verify-the-garage-server) before relying on
the storage.

### Growing Garage storage

The infrastructure root sets `allow_volume_expansion = true` on
`backup-zfs-retain`. Enabling [OpenEBS volume expansion](https://openebs.io/docs/main/user-guides/local-storage-user-guide/local-pv-zfs/advanced-operations/zfs-resize)
does not allocate space or resize any claim.

1. Run `make -C clusters/backup zfs-status`. Check the mirror's health and
   account for snapshots and other datasets. If the proposed increase
   would leave less than 20% headroom, expand the pool manually first
   and recheck its health and capacity.
2. Increase only the affected PVC request in the workload root. Review the
   workload plan for an in-place increase. Stop if it would replace a claim.
3. After applying, verify the PVC capacity and available space at the
   corresponding mount. Confirm the original PV and dataset are still in use.
4. Check `/garage layout show` inside the pod. Expanding a PVC does not
   update the initial Garage layout. Before applying a new layout version,
   remove `--single-node` from the StatefulSet command and roll out that
   change with the existing metadata. [Garage v2.4.1 refuses to start in
   single-node mode after layout version 1](https://github.com/deuxfleurs-org/garage/blob/v2.4.1/src/garage/server.rs#L184-L221).

## Install and verify Backup ZFS LocalPV

The Backup [OpenTofu infrastructure root](../../clusters/backup/tofu/) owns
the `openebs-zfs` namespace, `zfs-localpv` Helm release, and
`backup-zfs-retain` StorageClass. It uses the shared chart pin and the same
provider versions and RAM-only workflow. Use the existing private
`../homelab-opentofu-state` checkout. Backup's encrypted state is stored in
`backup-infrastructure.tfstate` with a separate wrapped key.
[Trust OpenTofu bootstrap](../../runbooks/trust-opentofu-bootstrap.md)

```zsh
make -C clusters/backup tools tofu-tools &&
  make -C clusters/backup tofu-validate &&
  make -C clusters/backup tofu-key-enroll
```

Touch the YubiKey for wrapping and again for independent recovery. For an
existing record, run `tofu-key-verify`. Commit and push
`backup-opentofu-state-r1.json` in the private wrapped-record checkout and
update the parent pin before using the key. [Wrapped Backup state key](../security/yubikey.md#opentofu-state-keys)

The operator validated the root, enrolled the key, and verified independent
YubiKey recovery. Private commit `0b93c74` added the wrapped infrastructure record.

As on Trust, the only node runs the control plane and workloads. For an
existing installation, use the [full Talos configuration preview](#reconcile-the-running-talos-configuration)
before applying. The scheduling change removes the
`node-role.kubernetes.io/control-plane: NoSchedule` taint.

With `backup-data` online and unlocked, run `make -C clusters/backup tofu-plan`.
Review the full root before applying. A fresh install includes the three
LocalPV resources plus MetalLB, Traefik, ESO, cert-manager and Metrics Server.
Stop if the plan includes an unexpected replacement or unrelated changes.

If the plan shows intended changes, run `make -C clusters/backup tofu-apply`
and review its confirmation prompt. Plan and apply each recover the
OpenTofu state key and the Backup Talos identity. Run
`make -C clusters/backup smoke-test-infrastructure` to verify driver registration,
readiness, `Retain` and `allowVolumeExpansion: true`.

If the apply changed state, review and publish the encrypted
`backup-infrastructure.tfstate` using the [shared publisher](../../runbooks/trust-opentofu-bootstrap.md#3-validate-plan-and-install).

```zsh
make -C clusters/backup tofu-state-publish
```

The default commit message is `Update Backup infrastructure state`.

During the original installation, OpenTofu created the three planned
resources, and all nine Backup smoke checks passed. The driver is ready on
`backup-cp1`, and `backup-zfs-retain` targets the encrypted `backup-data` pool.
The operator verified the encrypted infrastructure state envelope and
published the state to the private repository.

On 2026-12-18, explicitly setting `allow_volume_expansion = true` produced
an empty plan. The [pinned Kubernetes provider](https://github.com/hashicorp/terraform-provider-kubernetes/blob/v3.5.0/kubernetes/resource_kubernetes_storage_class_v1.go#L67-L72)
already defaults to `true`. All 18 Backup smoke checks passed, confirming
the live StorageClass allows expansion. A live PVC resize remains untested.

## Install and verify Backup MetalLB

Backup's infrastructure root uses [the shared MetalLB chart pin](../../clusters/common/helm/pins/metallb.json)
and native Layer 2 speaker configuration. The speaker can advertise from
`backup-cp1` with its control-plane load-balancer exclusion label. The
`backup-services` pool reserves `10.10.0.210–10.10.0.219` on VLAN 10
with automatic allocation disabled. The Traefik Service
explicitly requests `10.10.0.210` for shared HTTPS ingress.

From the operator workstation, preview the infrastructure changes.

```zsh
make -C clusters/backup tofu-plan
```

MetalLB accounts for three additions.
Review the `metallb-system` namespace, the `metallb` chart and the
`backup-metallb-config` release. The latter installs the pool and
advertisement after the controller and CRDs are ready.

```zsh
make -C clusters/backup tofu-apply &&
  make -C clusters/backup smoke-test-infrastructure
```

Confirm the fresh plan at the apply prompt. Verify the controller, speaker,
address range, allocation policy and Layer 2 advertisement in the smoke
results. Verify and publish the updated encrypted state as in the
[LocalPV procedure](#install-and-verify-backup-zfs-localpv). Verify actual
LAN reachability once Traefik requests the service address.

During installation the webhook refused connections while Helm was
creating the pool and advertisement. Helm rolled back
`backup-metallb-config`. The operator verified the encrypted state and
ran `make -C clusters/backup tofu-plan` again. The retry created only the
configuration release. All 10 smoke checks passed. The operator verified
the encrypted state envelope and published serial 5 to the private state repository.

## Install and verify Backup Traefik

The infrastructure root owns the `traefik` namespace and the shared
[Traefik Helm release](../../clusters/backup/tofu/traefik.tf). The
[chart values](../../clusters/backup/helm/values/infrastructure/traefik.yaml)
configure a non-default `traefik` IngressClass. The controller watches all
namespaces and its ClusterRole grants read access to Secrets across Backup.
It publishes the address assigned to the Traefik Service by MetalLB.

Each workload owns its namespace, Service, Ingress and TLS Secret. Set
`spec.ingressClassName: traefik` on the Ingress, reference the local TLS
Secret and point the workload hostname at `10.10.0.210`. Garage is the
first consumer.
[Traefik Kubernetes Ingress provider](https://doc.traefik.io/traefik/reference/install-configuration/providers/kubernetes/kubernetes-ingress/)

From the operator workstation, preview the infrastructure changes.

```zsh
make -C clusters/backup tofu-plan
```

Expect two Traefik resources, the `traefik` namespace and the Helm release.
Review the fresh plan at apply.

```zsh
make -C clusters/backup tofu-apply &&
  make -C clusters/backup smoke-test-infrastructure &&
  nc -vz -w 5 10.10.0.210 443
```

Check deployment readiness, the IngressClass, the MetalLB address and the single TCP 443
Service port. The connection test checks LAN reachability. Verify and
publish the updated encrypted state using the [LocalPV procedure](#install-and-verify-backup-zfs-localpv).
Verify the certificate and S3 traffic after the Garage route and TLS
Secret are deployed.

OpenTofu created the namespace and installed Traefik chart 43.2.0. All
11 smoke checks passed, including the IngressClass and Service checks.
The operator workstation connected to `10.10.0.210` on TCP port 443.
The operator verified the encrypted state envelope and published serial 7
to the private state repository.

## Prepare Garage HTTPS

Point the local UniFi A record for `s3.k8s-aux.simlun.se` at `10.10.0.210`.
The gateway resolver and workstation returned that address, and TCP 443
connected by hostname from the workstation.

Trust [published the production certificate](trust-cert-manager.md#first-production-publication)
to [`workload-kv/backup/garage/tls`](../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
on 2026-12-13. Backup's Garage reader synced it into a local TLS Secret.
On 2026-12-16 the public leaf certificate fingerprints matched on Trust
and Backup. The [live HTTPS check](#garage-https-results) confirmed that
Traefik served the same certificate.

### Check ESO prerequisites

From the operator workstation at the repository root, run
`make -C clusters/backup eso-preflight`. Outside a Backup admin session,
touch the YubiKey when prompted.
The command creates a temporary non-root pod in `default` using the pinned
maintenance image, with service account token mounting disabled. The pod
must resolve `bao.k8s-aux.simlun.se` to `10.10.0.200`, validate HTTPS and
confirm OpenBao is initialized and unsealed. The command deletes the pod
before querying Kubernetes for the service account issuer, advertised JWKS
URI and public signing key IDs and algorithms.

If interrupted, check for the printed pod name in `default`. The pod has a
90-second active deadline. No OpenBao login or service account token is
requested by the probe. The Garage reader exercises JWT authentication separately.

### Enroll Backup's public signing keys

From the repository root on the operator workstation, run the following
command. Outside a Backup admin session, touch the YubiKey when prompted.

```sh
make -C clusters/backup eso-issuer-enroll
```

This reads the [Kubernetes discovery and JWKS endpoints](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/#service-account-issuer-discovery)
through the authenticated Backup API. It checks the issuer against
`https://10.10.0.15:6443` and verifies each RS256 key ID using the
[Kubernetes public key hash](https://github.com/kubernetes/kubernetes/blob/master/pkg/serviceaccount/jwt.go).
It writes the current public keys in PEM format, indexed by key ID, to
`clusters/backup/openbao/jwt-issuer.json`. The output is public. The target
leaves Git staging and OpenBao unchanged.

Compare the issuer and all IDs with preflight before committing the record.
For rotation, review additions and removals against the previous record.
The command replaces the local file with the currently advertised set.
Keep an overlap of old and new valid keys during planned rotation and
investigate unexpected changes before updating Trust.

### Review the Garage TLS reader

The [consumer inventory](../../clusters/backup/openbao/consumers.json)
declares two readers in the `garage` namespace. The TLS service account is
`garage-tls-reader`, and its only KV grant is read access to
`backup/garage/tls` on `workload-kv`. The [inventory conventions](../layout.md#openbao-consumer-inventory)
keep this grant independent of Trust's certificate publisher.

Editing the inventory alone does not grant or revoke access. Follow the
[Trust reader preview and bootstrap procedure](trust-workload-secrets.md#backup-eso-reader-access)
before deploying ESO on Backup. During the original TLS rollout, Trust
applied all four operations and verified the issuer, role and policy.
A repeat preview reported zero operations.
The subsequent [Garage TLS sync](#configure-the-garage-reader-identity)
verified delivery through this reader. The [server reader](#provision-garage-server-secrets)
now has separate grants for the RPC secret and administration token.

## Install and verify Backup ESO

Backup's [infrastructure root](../../clusters/backup/tofu/external-secrets.tf)
manages the External Secrets Operator (ESO) controller, webhook, certificate
controller and CRDs. Trust and Backup use the same [chart and image pin](../../clusters/common/helm/pins/external-secrets.json).
The [Backup values](../../clusters/backup/helm/values/infrastructure/external-secrets.yaml)
enable namespaced `SecretStore` and `ExternalSecret` resources. They disable
PushSecrets and the cluster-wide variants of stores, external secrets,
generators and PushSecrets.
The controller needs a namespaced Role for each reader to request a service
account token. The workload root owns those grants and consumer resources.

From the operator workstation at the repository root, preview the change.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-plan
```

ESO adds the `external-secrets` namespace and Helm release. Check the image
digest for all three deployments and confirm `rbac.serviceAccountTokenCreate` is false.
Review the fresh plan again at the apply prompt.

```zsh
make -C clusters/backup tofu-apply &&
  make -C clusters/backup smoke-test-infrastructure
```

The ESO check requires all three deployments to be available and the
`SecretStore` and `ExternalSecret` CRDs to be established. Verify and
publish the encrypted state after review.

```zsh
make -C clusters/backup tofu-state-publish MESSAGE='Record Backup ESO infrastructure state'
```

The operator installed ESO 2.11.0 and all 12 Backup smoke checks passed.
The shared publisher verified the encrypted envelope and pushed infrastructure
state serial 9 to the private state repository at `2d830fa`.
The [Garage readers](#configure-the-garage-reader-identity) use this controller
to synchronize the certificate, RPC secret and administration token.

## Install and verify Backup cert-manager

The [infrastructure root](../../clusters/backup/tofu/cert-manager.tf) installs
the [shared v1.21.2 chart](../../clusters/common/helm/pins/cert-manager.json).
The [Backup values](../../clusters/backup/helm/values/infrastructure/cert-manager.yaml)
retain the standard CRDs and disable the [ACME request, order and challenge
controllers](https://cert-manager.io/docs/cli/controller/). The chart still
installs the Order and Challenge CRDs. Trust keeps the Cloudflare token
and both Let's Encrypt issuers. ESO continues to deliver the Garage and
Headlamp certificates from OpenBao.

At `ae8ec0e`, both infrastructure roots validated after the chart pins
moved. The Trust plan was empty. Backup added only the `cert-manager`
namespace and release. All 31 smoke checks passed, including readiness of
the controller, webhook, CA injector and four `cert-manager.io` CRDs.
Backup had no ACME Issuer or ClusterIssuer. The repeat plan was empty.
The operator published encrypted `backup-infrastructure.tfstate`
[serial 11 at `d500f6c`](https://github.com/simlun-ai/homelab-opentofu-state/commit/d500f6ce71be6fd6671a08d96a7a859f509773b1)
on `main`.

On a rebuild, use the [full infrastructure root](#install-and-verify-backup-zfs-localpv).
OpenTofu installs cert-manager before Metrics Server. Stop if Backup asks
for Cloudflare credentials.

If a check fails, inspect the rollout and issuer inventory in a
[Backup admin shell](#open-an-admin-shell). Check events before retrying.
Preserve the CRDs and any existing certificate resources.

```zsh
kubectl -n cert-manager get deployments,pods,jobs
kubectl -n cert-manager get events --sort-by=.metadata.creationTimestamp
kubectl get issuers.cert-manager.io -A
kubectl get clusterissuers.cert-manager.io
```

## Install and verify Backup Metrics Server

The [Backup release](../../clusters/backup/tofu/metrics-server.tf) uses the
[same chart 3.14.0 and image v0.9.1 digest](../../clusters/common/helm/pins/metrics-server.json)
as Trust. The [values](../../clusters/backup/helm/values/infrastructure/metrics-server.yaml)
select cert-manager. The chart creates a self-signed Issuer and Certificate
in `kube-system`. The CA injector populates the APIService CA bundle so the
Kubernetes API server can verify Metrics Server. As on Trust,
`--kubelet-insecure-tls` disables certificate verification only when
Metrics Server connects to the kubelet over HTTPS.

From the workstation repository root, exit any Trust session, update the
private state checkout and preview Backup infrastructure.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-validate &&
  make -C clusters/backup tofu-plan
```

For the first install on a cluster with cert-manager already running,
expect only `helm_release.metrics_server` in `kube-system`. Stop on any
other addition, change or deletion. Review the fresh plan at the apply
prompt. If the release is already installed and the plan is empty, skip
the apply and proceed to verification.

```zsh
make -C clusters/backup tofu-apply
```

In a [Backup admin shell](#open-an-admin-shell), wait for issuance and API
registration. Expect CPU and memory values for `backup-cp1`.

```zsh
kubectl -n kube-system wait --for=condition=Ready --timeout=120s \
  issuer.cert-manager.io/metrics-server-issuer certificate.cert-manager.io/metrics-server &&
  kubectl wait --for=condition=Available --timeout=120s apiservice/v1beta1.metrics.k8s.io &&
  kubectl top nodes
```

If issuance fails, inspect the Issuer and Certificate events. If the API
is unavailable, check the CA injection annotation, CA bundle, Service
and Deployment before retrying.

```zsh
kubectl -n kube-system describe issuer.cert-manager.io/metrics-server-issuer certificate.cert-manager.io/metrics-server
kubectl describe apiservice/v1beta1.metrics.k8s.io
kubectl -n kube-system get deployment,service -l app.kubernetes.io/instance=metrics-server
```

The infrastructure checks require a ready local Issuer and Certificate
and an available APIService with TLS verification and an injected CA bundle.

```zsh
make -C clusters/backup smoke-test-infrastructure
```

After Headlamp is installed, the workload suite verifies CPU and memory
access as the viewer. [Check the Nodes page](#verify-the-backup-headlamp-certificate-and-login)
at that stage. Repeat the infrastructure plan now.

```zsh
make -C clusters/backup tofu-plan
```

If the apply changed state, publish the encrypted infrastructure state
after successful verification and an empty repeat plan.

```zsh
make -C clusters/backup tofu-state-publish MESSAGE='Record Backup Metrics Server with local certificate issuance'
```

### Backup Metrics Server results

On 2026-12-20 at `0f4a9b0`, OpenTofu added only `helm_release.metrics_server`
in `kube-system`. The local Issuer and Certificate reached Ready. The
`v1beta1.metrics.k8s.io` APIService became available with an injected CA
bundle and TLS verification enabled.

All 34 Backup smoke checks passed, including the node metrics request as
the Headlamp viewer. At verification time, `kubectl top nodes` reported
564m CPU (14%) and 2854 MiB memory (39%) for `backup-cp1`. The operator
also confirmed CPU and memory usage on Headlamp's Nodes page.
The repeat infrastructure plan was empty. The operator published encrypted
`backup-infrastructure.tfstate` [serial 12 at `1c6b448`](https://github.com/simlun-ai/homelab-opentofu-state/commit/1c6b4481b1321389b51d2e354298f8ea25c02d5d)
on `main`.

## Prepare the Backup workload root

The [workload root](../../clusters/backup/tofu-workload/) uses the same
locked Helm and Kubernetes providers as infrastructure. Its state lives
in `../homelab-opentofu-state/backup-workload.tfstate`. The external key
provider uses a [separate workload key](../security/yubikey.md#opentofu-state-keys)
for state and plan encryption. ESO stays in infrastructure.

From the homelab root on the operator workstation, validate the configuration
and enroll the key once. Use the existing Backup tools and initialized
private wrapped-record checkout.

```zsh
make -C clusters/backup tofu-workload-validate &&
  make -C clusters/backup tofu-workload-key-enroll
```

Touch the YubiKey for wrapping and again for independent recovery. For
an existing record, run `make -C clusters/backup tofu-workload-key-verify`.
Publish only `backup-opentofu-workload-state-r1.json` in the private
wrapped-record repository and update the `secrets/wrapped` pin in homelab.

The operator validated the root on the workstation, enrolled the workload
key and verified independent YubiKey recovery. The wrapped record is
included in the private submodule pin at `27077dc`.

### Provision Garage server secrets

The [Garage v2.4.1 configuration](https://github.com/deuxfleurs-org/garage/blob/v2.4.1/doc/book/reference-manual/configuration.md#rpc_secret)
requires a 32-byte RPC key encoded as hex. The [static administration token](https://github.com/deuxfleurs-org/garage/blob/v2.4.1/doc/book/reference-manual/configuration.md#admin_token)
has full administrative scope and no expiry. Keep both internal. Issue
separate, bucket-scoped S3 credentials when testing the deployed service.

| OpenBao declaration under `workload-kv/backup/garage/` | Generator | Backup Secret | Key |
| --- | --- | --- | --- |
| [rpc-secret](../../secrets/openbao/workload-kv/backup/garage/rpc-secret.yaml) | 32 random bytes, hex | `garage-rpc-secret` | `rpcSecret` |
| [admin-token](../../secrets/openbao/workload-kv/backup/garage/admin-token.yaml) | 32 random bytes, base64url | `garage-admin-token` | `adminToken` |

Both values live in OpenBao and use Raft snapshot recovery.
After data loss, [restore OpenBao](../../runbooks/trust-openbao-restore.md) before
seeding. Never regenerate a missing credential that was already in use.

From the workstation at the repository root, review the declarations
and [Trust operator policies](trust-workload-secrets.md#inventory-policies).

```zsh
make -C secrets validate &&
  make -C secrets list VERBOSE=1 &&
  make -C clusters/trust openbao-eso-preview
```

The preview covers all Backup readers. Review the
[Garage and Headlamp grants](trust-workload-secrets.md#backup-eso-reader-access).
An up-to-date installation should report zero operations.
After review, reconcile Trust and confirm that a second preview is empty.

```zsh
make -C clusters/trust openbao-secrets-bootstrap &&
  make -C clusters/trust openbao-eso-preview
```

Run `make -C secrets check` separately. If the server entries are `PRESENT`,
skip seeding. Review every missing path because [seeding](trust-workload-secrets.md#check-and-seed)
covers the entire inventory. On the first server rollout the check exited
nonzero with only the two new entries `MISSING`. Run the following only
after confirming first creation.

```zsh
make -C secrets seed &&
  make -C secrets check &&
  make -C secrets seed
```

On 2026-12-18 the [first Garage seed](trust-workload-secrets.md#check-and-seed)
created both server entries. The check confirmed all six entries were
`PRESENT` and the repeat seed created nothing. Rotation is a separate operation.

### Configure the Garage reader identity

The workload root declares the `garage` namespace and an
[OpenBao reader release](../../clusters/backup/tofu-workload/openbao-readers.tf).
The [consumer inventory](../../clusters/backup/openbao/consumers.json)
supplies both reader identities. The chart disables automatic token mounting
on `garage-tls-reader` and `garage-server-reader`. Each namespaced Role grants
`create` on `serviceaccounts/token` for its account alone. Each RoleBinding names
only the `external-secrets` controller account in `external-secrets`.
See [Kubernetes RBAC for subresources](https://kubernetes.io/docs/reference/access-authn-authz/rbac/#referring-to-resources).

The shared chart creates a namespaced `garage-tls` SecretStore. ESO requests
a token for `garage-tls-reader` with audience `backup-eso-garage-tls` and
logs in to Trust's `backup-eso` JWT mount with role `garage-tls`.

The [TLS ExternalSecret](../../clusters/backup/helm/charts/garage/templates/tls.yaml)
uses this store. Every five minutes ESO reads
`backup/garage/tls` from `workload-kv` in one request so both fields come
from the same revision. It copies only `tls.crt` and `tls.key` into the
`garage-tls` Secret of type `kubernetes.io/tls`. ESO owns this Secret.
Deleting the ExternalSecret also removes the local Secret.

The [server ExternalSecrets](../../clusters/backup/helm/charts/garage/templates/server-secrets.yaml)
use the `garage-server` SecretStore and JWT role with service account
`garage-server-reader`. Each maps only the `value` property of its own KV
entry into a separate Secret every five minutes. OpenTofu and Helm receive
only the public references.

### Deploy the Garage server

The [Garage chart](../../clusters/backup/helm/charts/garage/) now includes
one StatefulSet replica running the digest-pinned v2.4.1 image as UID and
GID `1000`. The [public configuration](../../clusters/backup/helm/charts/garage/templates/config.yaml)
uses LMDB, enables data and metadata fsync, and sets replication to one.
The [StatefulSet](../../clusters/backup/helm/charts/garage/templates/statefulset.yaml)
starts `/garage server --single-node`. On an empty installation Garage
initializes layout version 1 from the data filesystem. It creates no
default S3 key or bucket. Keep the replica count at one.

The pod reads `GARAGE_RPC_SECRET` and `GARAGE_ADMIN_TOKEN` from the
[server Secrets](#provision-garage-server-secrets). ConfigMap changes roll
the pod via a checksum. After rotating a server credential, confirm ESO
has synced the new value and restart the pod to reload its environment.
The pod has no mounted Kubernetes API token.

Use path-style S3 requests in region `garage`. The ClusterIP Service
`garage` and the StatefulSet's headless Service `garage-headless` expose
only S3 on TCP 3900. RPC and administration listen on loopback at ports
3901 and 3903. The native readiness probe runs `/garage health --quiet`.
The [Ingress](../../clusters/backup/helm/charts/garage/templates/ingress.yaml)
uses the `traefik` class and `websecure` entrypoint. Traefik terminates TLS
using `garage/garage-tls` and forwards the root path and all subpaths over
HTTP to `garage:3900`. Keep the original Host header and avoid path rewrites
or buffering middleware on signed S3 requests.

After [provisioning the server secrets](#provision-garage-server-secrets),
review the [storage design](#garage-storage-design) and run the combined
workload plan from the homelab root.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-workload-plan
```

The upgrade from chart `0.3.0` to `0.4.0` added the Ingress through an
in-place update of `helm_release.garage`. A fresh installation now creates
the Garage namespace, both claims and both Garage Helm releases, plus
the [Headlamp namespace, reader and application](#deploy-backup-headlamp).
On a fresh installation, first [publish both certificates](#prepare-backup-headlamp-tls)
and configure the readers' OpenBao grants. Verify both applications before
publishing the combined state.
Stop on replacement, deletion or unexpected changes. Verify each
reader's name, service account, mount and audience. A repeat plan should be empty.

After reviewing the plan, run the following from the homelab root.

```zsh
make -C clusters/backup tofu-workload-apply &&
  make -C clusters/backup smoke-test-workload
```

Allow ESO and Traefik time to reconcile. Rerun the smoke test if sync is still pending.
The checks inspect all reader accounts and their RBAC, require all SecretStores
and the three Garage ExternalSecrets to report Ready and verify the source and
target mappings and refresh timestamps. They never fetch the Secrets.
They also check the Garage rollout, both bound claims against their
requested capacities, the internal S3 Service, the Ingress and an anonymous
HTTPS request. Check reader permissions separately. Follow the
[initial server checks](#verify-the-garage-server)
on first installation. For the Ingress upgrade, continue with
[HTTPS verification](#verify-garage-https) and leave the pod running.
If Helm rolls back, inspect the pod events and claims before retrying.
The claims can already contain data.

### Verify the Garage server

In a [Backup admin shell](#open-an-admin-shell), inspect the live node,
the layout and the two bindings. Record the node ID, PV names, CSI volume
handles and matching datasets for recovery.

```zsh
kubectl -n garage get statefulset,pod,service,pvc &&
  kubectl -n garage exec garage-0 -- /garage node id --quiet &&
  kubectl -n garage exec garage-0 -- /garage status &&
  kubectl -n garage exec garage-0 -- /garage layout show &&
  kubectl get pv -o custom-columns='CLAIM:.spec.claimRef.name,PV:.metadata.name,DRIVER:.spec.csi.driver,HANDLE:.spec.csi.volumeHandle,RECLAIM:.spec.persistentVolumeReclaimPolicy' &&
  make -C clusters/backup zfs-status
```

Expect one healthy node, layout version 1 on first install, and capacity
consistent with the `5Ti` data mount. Stop if Garage reports a fallback
capacity or the whole mirror. Check for two retained LocalPV volumes.
The ZFS report shows key availability. Separately verify that both child
datasets report `encryptionroot=backup-data`, `encryption=aes-256-gcm`
and `keystatus=available` using the Talos maintenance container.

For initial acceptance, port-forward the S3 Service to workstation
loopback. Use a disposable bucket and a short-lived key with read and
write access only to that bucket. Keep credentials in memory and out of
terminal output, history and files. Upload a random 1 MiB object and
record its SHA-256. Replace only the pod, wait for readiness and reconnect
the port-forward. Verify the same node ID, both original PVs and an
identical download checksum. This exercises writes to both mounts.
Remove the object, key and bucket and close the port-forward.

Review the encrypted workload state and publish it from the repository root.

```zsh
make -C clusters/backup tofu-workload-state-publish MESSAGE='Record Garage server and retained volumes on Backup'
```

### Garage deployment and persistence results

The operator applied the reviewed workload plan at `1fa3ddf`. OpenTofu
created both claims and upgraded the Garage chart from `0.2.0` to `0.3.0`
in place. It destroyed nothing. All 21 Backup smoke checks passed,
including the server rollout, bound storage and internal S3 Service.

On 2026-12-19, Garage v2.4.1 reported one healthy node on `backup-cp1`
with layout version 1, zone `dc1` and 5.0 TiB usable capacity. The node ID
was `f09fdf5041f6e580fb6a991afcbf305db9226ad2e089e4b0e3b5b05676246128`.
Use these bindings when checking recovery. Each PV name equals its
`zfs.csi.openebs.io` volume handle. Both PVs have reclaim policy `Retain`.

| Claim | PV name and CSI handle | Mounted ZFS dataset | Quota |
| --- | --- | --- | ---: |
| `garage-meta` | `pvc-64780596-17e5-4b32-bd0f-cd5e3525ed31` | `backup-data/pvc-64780596-17e5-4b32-bd0f-cd5e3525ed31` | 64 GiB |
| `garage-data` | `pvc-49221ec8-d481-4e1b-8408-ce4ac64c87e6` | `backup-data/pvc-49221ec8-d481-4e1b-8408-ce4ac64c87e6` | 5 TiB |

The mirror was online with no known data errors. Both datasets reported
`encryptionroot=backup-data`, `encryption=aes-256-gcm`, `keystatus=available`
and `compression=lz4`. Both had `reservation`, `refreservation` and
`refquota` set to `none`.

Through a loopback port-forward to the Garage Service, the operator
uploaded a random 1 MiB object and verified its SHA-256 before and after
replacing `garage-0`. The Garage node ID, PVC and PV UIDs and both CSI
handles stayed the same. Cleanup removed the object, scoped key
and bucket. The operator published encrypted `backup-workload.tfstate`
serial 4 to `homelab-opentofu-state` on `main` at `2da816b`.

### Verify Garage HTTPS

After [DNS and certificate setup](#prepare-garage-https), run the Backup
smoke suite from the operator workstation on the LAN. With Headlamp and
[Metrics Server](#install-and-verify-backup-metrics-server) deployed, expect 34 checks.
The HTTPS check uses the workstation trust store and requires an anonymous
`GET /` to return HTTP 403 with S3 error `AccessDenied` and region `garage`.

In a [Backup admin shell](#open-an-admin-shell), compare the public leaf
certificate in the synced Secret with the one served by Traefik. Stop if
the chain, hostname or fingerprints fail verification.

```zsh
(
  set -e -o pipefail
  host=s3.k8s-aux.simlun.se
  kubectl -n garage get ingress garage
  synced=$(kubectl -n garage get secret garage-tls -o 'jsonpath={.data.tls\.crt}' |
    base64 --decode | openssl x509 -noout -fingerprint -sha256)
  served=$(openssl s_client -connect "$host:443" -servername "$host" \
    -verify_hostname "$host" -verify_return_error </dev/null |
    openssl x509 -noout -fingerprint -sha256)
  printf 'Synced  %s\nServed  %s\n' "$synced" "$served"
  [[ -n "$synced" && "$synced" == "$served" ]]
)
```

For signed acceptance, use `make python` with boto3 and a disposable bucket
and short-lived read/write key as in the [internal test](#verify-the-garage-server).
Use `https://s3.k8s-aux.simlun.se`, SigV4, path-style addressing and region
`garage`. Keep TLS and checksum verification enabled. Verify a 1 MiB object
and a 17 MiB multipart object with 8 MiB parts. Include a nested key with
a space, plus sign and non-ASCII text. Compare the byte count and SHA-256
of each download to its original. Remove the objects, key and bucket.

- Use `upload_fileobj` and `download_fileobj` with an 8 MiB multipart
  threshold and chunk size for this test. In an isolated rehearsal,
  Garage v2.4.1 returned the composite CRC32 for a multipart object.
  A single boto3 1.45.5 `get_object` read raised `FlexibleChecksumError`
  both directly and through Traefik. Ranged downloads matched the original
  bytes. Test each backup client's upload and restore behavior before use.
- Allow each part to finish within Traefik's default
  [60-second request read timeout](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/#opt-transport-respondingTimeouts-readTimeout).
  Avoid repeated slashes and standalone `.` or `..` path segments in keys.
  [Path sanitization](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/#sanitizepath)
  can change the signed path.

After verification, review and publish the encrypted workload state.

```zsh
make -C clusters/backup tofu-workload-state-publish MESSAGE='Route Garage S3 over HTTPS on Backup'
```

If Garage serves an expired or unexpected certificate, check the
[Trust publisher](trust-cert-manager.md#publish-the-garage-certificate)
and the Garage ExternalSecret refresh status. Confirm Trust published the
replacement to OpenBao and ESO synchronized it to Backup. Repeat the
fingerprint comparison above to verify the certificate served by Traefik.

### Garage HTTPS results

On 2026-12-19 the operator applied the reviewed plan at `921cb1c`.
OpenTofu upgraded only `helm_release.garage` from chart `0.3.0` to
`0.4.0` in place. All 23 Backup smoke checks passed, including the
S3-only Ingress and the expected anonymous `AccessDenied` response.

The operator workstation verified the chain and hostname at
`https://s3.k8s-aux.simlun.se` via Traefik at `10.10.0.210:443`.
The served leaf's SHA-256 fingerprint matched `garage/garage-tls` and
the fingerprint recorded on Trust on 2026-12-16.

Signed uploads and downloads passed for a 1 MiB object and a 17 MiB
object in three parts. Both downloads matched the original byte count
and SHA-256. The multipart test used a ranged download. The
[single-GET checksum issue](#verify-garage-https) remains relevant when
testing each backup client's restore path. The operator removed both
objects, the scoped key and the bucket, then published encrypted
`backup-workload.tfstate` serial 5 to `homelab-opentofu-state` on
`main` at `e079ea2`.

[Client verification and restores](../backup-and-restore.md#other-backup-coverage)
remain untested with real workloads.

### Garage reader rollout history

The original TLS apply created the namespace and two Helm releases.
All 15 Backup smoke checks passed.

**Result (2026-12-18)** OpenTofu updated both Helm releases in place with
no additions or destroys. All 18 Backup smoke checks passed, including
reader token grants, both SecretStores and all three ExternalSecrets.
The operator published encrypted `backup-workload.tfstate` serial 2 at
`23746ba` on the state repository's `main` branch.

Inspect synchronization with the [shared kubectl target](../layout.md#tool-versions-and-command-scopes)
without reading the Secret contents.

```zsh
make -s -C clusters/backup kubectl KUBECTL_ARGS='-n garage get secretstore,externalsecret'
```

## Prepare Backup Headlamp TLS

On 2026-12-19, the UniFi resolver and the operator workstation both
resolved `headlamp-backup.k8s-aux.simlun.se` to `10.10.0.210`. The
workstation reached Traefik on TCP 443. To repeat the connectivity check,
run from the workstation.

```zsh
dig +short @10.10.0.1 headlamp-backup.k8s-aux.simlun.se A &&
  getent ahostsv4 headlamp-backup.k8s-aux.simlun.se &&
  nc -vz -w 5 headlamp-backup.k8s-aux.simlun.se 443
```

### Publish the certificate from Trust

The [declaration](../../secrets/openbao/workload-kv/backup/headlamp/tls.yaml)
uses the [Trust certificate factory](trust-cert-manager.md#publish-the-garage-certificate)
and production DNS-01 issuer. From the repository root, use a Trust admin
session or run outside any session. Start with the existing Garage installation.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C secrets validate &&
  make -C clusters/trust tofu-workload-plan &&
  make -C clusters/trust openbao-eso-preview
```

Expect two additions on Trust, the namespace and Helm release named
`cert-backup-headlamp`. The preview should show just the
[Headlamp reader policy and role](trust-workload-secrets.md#backup-eso-reader-access).
Stop if Garage changes or anything would be deleted. Review the publisher
and operator policies separately. Bootstrap also binds the Trust publisher
to `workload-kv/backup/headlamp/tls` and grants the check policy access to
its metadata. After review, reconcile access and expect an empty repeat preview.

```zsh
make -C clusters/trust openbao-secrets-bootstrap &&
  make -C clusters/trust openbao-eso-preview
```

Review the fresh plan at the apply prompt.

```zsh
make -C clusters/trust tofu-workload-apply
```

Allow time for issuance and ESO publication, then verify both publishers
and all seven OpenBao entries.

```zsh
make -C clusters/trust smoke-test-workload &&
  make -C secrets check &&
  make -C clusters/trust tofu-workload-plan
```

If publication stalls, inspect the Certificate, SecretStore and PushSecret
without reading the TLS Secret. For a lost certificate, restore publisher
access and let cert-manager reissue it. Seeding skips certificates.

```zsh
make -s -C clusters/trust kubectl KUBECTL_ARGS='-n cert-backup-headlamp get certificates.cert-manager.io,secretstores.external-secrets.io,pushsecrets.external-secrets.io'
```

Once `workload-kv/backup/headlamp/tls` is `PRESENT` and the plan is empty,
publish the encrypted Trust state.

```zsh
make -C clusters/trust tofu-workload-state-publish MESSAGE='Record Backup Headlamp certificate publisher'
```

### Publisher and reader verification

On 2026-12-19, the inventory passed with 22 wrapped records and seven
OpenBao declarations. Trust reconciled the two planned Backup reader
operations. Readback matched the inventory and the repeat preview was
empty. OpenTofu added only the publisher namespace and release. All 25
Trust checks passed, including both certificate publishers. All seven
OpenBao entries were present and the follow-up plan was empty. The operator
published [Trust workload state serial 22](https://github.com/simlun-ai/homelab-opentofu-state/commit/998b050).

Backup then added only the namespace and `openbao-readers` release for
Headlamp. All 23 checks passed, including the reader's token grant,
the `headlamp-tls` SecretStore and Garage HTTPS. The repeat plan was empty.
The operator published [Backup workload state serial 6](https://github.com/simlun-ai/homelab-opentofu-state/commit/e332fe9).
That checkpoint preceded the application's ExternalSecret.

## Deploy Backup Headlamp

The [workload release](../../clusters/backup/tofu-workload/headlamp.tf)
uses the [shared v0.45.0 pin](../../clusters/common/helm/pins/headlamp.json).
The [Backup values](../../clusters/backup/helm/values/workloads/headlamp.yaml)
configure ESO to fetch the certificate and key together from
`backup/headlamp/tls` every five minutes. Traefik terminates TLS with
`headlamp/headlamp-tls` on `websecure` and forwards HTTP to the internal
`headlamp:80` Service.

Exit any Trust session. From the workstation at the repository root, review
the Backup workload plan.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-workload-plan
```

An up-to-date installation should report no changes. Skip the apply in
that case. Starting from [the reader rollout](#publisher-and-reader-verification),
expect only `helm_release.headlamp` to be added. Check the Backup context,
pinned image, hostname and viewer bindings. Stop on any change to existing
Garage resources, readers or storage. On a new cluster, the
[combined workload plan](#deploy-the-garage-server) includes Garage,
the Headlamp namespace and its reader as well. Check the `headlamp-tls-reader`
account, `backup-eso` mount and `backup-eso-headlamp-tls` audience.

For a new deployment, review the fresh plan at the apply prompt.

```zsh
make -C clusters/backup tofu-workload-apply
```

In a [Backup admin shell](#open-an-admin-shell), wait for ESO before
checking HTTPS. If authentication fails after a successful apply, open a
fresh Backup shell and resume here.

```zsh
kubectl -n headlamp wait --for=condition=Ready \
  externalsecret.external-secrets.io/headlamp-tls --timeout=5m &&
  make -C clusters/backup smoke-test
```

With Metrics Server installed, expect 34 checks. The six Headlamp checks cover
rollout, internal Service, TLS synchronization, Ingress, trusted HTTPS
and viewer permissions. The
suite impersonates the viewer to check that it can list nodes and pods,
cannot get Secrets in Headlamp or list them in Garage and cannot patch
Headlamp Deployments. It issues no viewer token.

### Verify the Backup Headlamp certificate and login

In a [Backup admin shell](#open-an-admin-shell), compare the public leaf
fingerprints and verify the hostname and chain. Stop on any mismatch.

```zsh
(
  set -e -o pipefail
  host=headlamp-backup.k8s-aux.simlun.se
  kubectl -n headlamp get ingress headlamp
  synced=$(kubectl -n headlamp get secret headlamp-tls -o 'jsonpath={.data.tls\.crt}' |
    base64 --decode | openssl x509 -noout -fingerprint -sha256)
  served=$(openssl s_client -connect "$host:443" -servername "$host" \
    -verify_hostname "$host" -verify_return_error </dev/null |
    openssl x509 -noout -fingerprint -sha256)
  printf 'Synced  %s\nServed  %s\n' "$synced" "$served"
  [[ -n "$synced" && "$synced" == "$served" ]]
)
```

Open [Backup Headlamp](https://headlamp-backup.k8s-aux.simlun.se/).
Copy a one-hour token for the [shared viewer](../../clusters/common/helm/values/headlamp-viewer.yaml)
directly to the clipboard. Keep it out of terminal output and logs.

```zsh
make -s --no-print-directory -C clusters/backup headlamp-login-token | pbcopy
```

Sign in, clear the clipboard and confirm the `backup` context shows
`backup-cp1` and Garage workloads. Once [Metrics Server](#install-and-verify-backup-metrics-server)
is installed, check CPU and memory usage on the Nodes page.
After verifying Garage and Headlamp, confirm an empty plan, then publish
the encrypted state.

```zsh
make -C clusters/backup tofu-workload-plan
```

```zsh
make -C clusters/backup tofu-workload-state-publish MESSAGE='Record Backup Headlamp HTTPS and viewer access'
```

### Backup Headlamp results

On 2026-12-19, OpenTofu added only `helm_release.headlamp` at `c6c68a1`.
The `headlamp-tls` ExternalSecret reached Ready and all 29 Backup smoke
checks passed. Traefik returned HTTP 200 for `headlamp-backup.k8s-aux.simlun.se`
at `10.10.0.210:443`. OpenSSL verified the chain and hostname. The served
leaf's SHA-256 fingerprint matched the certificate in `headlamp/headlamp-tls`.

The operator signed in with a one-hour viewer token and confirmed that the
`backup` context showed `backup-cp1` and the Garage and Headlamp workloads.
The repeat workload plan showed no changes. The operator published encrypted
`backup-workload.tfstate` [serial 7 at `25f06c4`](https://github.com/simlun-ai/homelab-opentofu-state/commit/25f06c42a4c4d40b147ffd78b3b0d44e6c112533)
on `main`.

### Troubleshoot Backup Headlamp certificate delivery

If the page fails, check rollout, the reader, synchronization and routing
from the Backup shell without printing Secret contents.

```zsh
kubectl -n headlamp get deployment,service,ingress,secretstore,externalsecret
```

For a missing source, [check Trust publication](#publish-the-certificate-from-trust).
For a failed reader, review [Backup ESO access](trust-workload-secrets.md#backup-eso-reader-access).
If Headlamp serves an expired or unexpected certificate, verify that the
publisher and ExternalSecret refreshed. Repeat the [fingerprint comparison](#verify-the-backup-headlamp-certificate-and-login)
against the replacement certificate. Traefik uses the Secret directly.
Headlamp has no TLS files to reload.

## Reconcile the running Talos configuration

From the operator workstation, run `make -C clusters/backup config-preview`
and touch the YubiKey for the Backup identity. The target checks that the
committed bundle matches the patches, then generates the full machine
configuration in memory from the bundle, pinned release, and recovered
Talos identity. It checks the authenticated node UUID and MD system disk, compares
all configuration documents, and asks the running node to validate any
changes in no-reboot dry-run mode. It summarizes changed fields without
printing their values. Review the field names against the repository diff
and investigate any unexpected changes before applying.

After reviewing the preview, run `make -C clusters/backup config-apply`.
It runs the same preflight, applies the full desired configuration through
the authenticated no-reboot API, and checks for remaining differences.
Run `make -C clusters/backup smoke-test` to verify cluster health and the
[eight-hour Kubernetes admin certificate policy](../security/security.md#kubernetes-admin-certificates)
on a freshly issued certificate.

Use [the installation targets](#first-encrypted-boot) for a fresh machine
in maintenance mode.

The operator applied the rendered configuration on `backup-cp1`. The
post-apply check confirmed the installer configuration and scheduling
matched the repository. The Talos health check passed, including
Kubernetes readiness and node schedulability.

**Verified on 2026-12-16.** Backup first issued one-hour Kubernetes admin
certificates, then switched to eight hours. Both previews showed only
`cluster.adminKubeconfig.certLifetime`. After each no-reboot apply,
the live configuration matched the repository and all 16 smoke checks
passed. The latest run verified eight hours on a freshly issued certificate.

## Upgrade Talos

Use the [shared Talos upgrade runbook](../../runbooks/talos-upgrade.md).
Backup uses the pinned amd64 Image Factory schematic and Talos's native
upgrade and reboot flow. The maintenance ISO has its own pin. The install
targets use the version and installer in
[`talos/release.json`](../../clusters/backup/talos/release.json). Keep Trust's KMS adapter available during the reboot.
