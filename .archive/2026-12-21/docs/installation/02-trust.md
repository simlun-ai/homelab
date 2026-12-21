# 02 - Trust

Trust is a single-node Talos cluster on `k8s-aux` (VLAN 10). The Pi
`trust-cp1` uses `10.10.0.10/24`. Its encrypted system volumes unlock
through the independent coordinator KMS on `ups-aux` (`10.10.0.5`).
See the [hardware inventory](../../../../docs/inventory.md#trust) and the
[coordinator runbook](01-main-coordinator.md).

**Before KMS enrollment or installation**, check the Pi console for
`10.10.0.10` in maintenance mode. If it shows the old DHCP address
`10.10.0.246` or any other address, stop. Check VLAN 10 and boot the
[pinned early-network ISO](#prepare-boot-media) before continuing.

## Current position

- Trust runs Talos v1.14.6 on two OS SSDs in RAID1. A separate encrypted
  ZFS mirror provides `trust-data`. Both single-member boot and
  [OS mirror repair](#replace-an-os-raid1-member) have been verified.
- [Infrastructure](#deploy-trust-infrastructure) and [workloads](trust-openbao.md)
  are installed. The [December rebuild](#clean-reinstall-and-openbao-recovery)
  restored OpenBao from R2 and [Backup verified encrypted boot](03-backup.md#verify-backup-kms-after-trust-recovery).
  Pi and Metal KMS adapters remain pending.
- On 2026-12-20 the operator reported 25/25 [smoke checks](#smoke-test-the-running-installation)
  and zero changes in both Trust OpenTofu plans.

## Open an admin shell

Reuse the Trust shell while its countdown is active. To start one after
[workstation setup](#prepare-the-operator-workstation), run from the
repository root in a regular terminal.

```zsh
make -C clusters/trust admin-session
```

Touch the YubiKey once. When the prompt shows `[trust,7h59m]` or a
similar countdown, check the node. Run the full suite only on a complete
installation.

```zsh
kubectl get nodes && talosctl version
```

Expect `trust-cp1` and no further touches for these commands. Use a
separate terminal for another cluster. Type `exit` to remove this session's
credentials. Your shell's normal history settings apply.
See [interactive admin sessions](../../../../docs/security/security.md#interactive-admin-sessions)
for Bash and Zsh selection, expiry and separate authorization.

## Smoke test the running installation

From the operator workstation on the Trust LAN, use the [scoped tools and
workstation Python environment](#prepare-the-operator-workstation) and the
existing wrapped Trust identity. Each command reuses an active Trust
session or prompts for a YubiKey touch.

| When to run | Command | Coverage |
| --- | --- | --- |
| After the infrastructure root is ready | `make -C clusters/trust smoke-test-infrastructure` | 14 checks covering Talos, Kubernetes, ZFS, LocalPV, MetalLB, cert-manager, Metrics Server and coordinator KMS TLS. The boot window can stay locked. |
| After the workload root is ready | `make -C clusters/trust smoke-test-workload` | 11 checks covering OpenBao, scheduled backup and restore, ESO, certificate publication, Zot, Headlamp and the Backup KMS adapter. |
| Routine verification | `make -C clusters/trust smoke-test` | All 25 checks in one session with one summary. |

On a fresh install the workload checks require a successful scheduled
backup and isolated restore. A manual Job does not count. See
[verify a scheduled backup and restore](../../../../runbooks/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore).

Each read-only check reports pass or fail. A failure returns a nonzero exit
status. The infrastructure suite checks the [eight-hour Kubernetes admin
certificate policy](../../../../docs/security/security.md#kubernetes-admin-certificates).

## Reconcile the running Talos configuration

On the operator workstation, preview the full configuration for the
installed `trust-cp1`. Touch the YubiKey for the existing Trust identity.

```zsh
make -C clusters/trust config-preview
```

The target checks the committed render, generates the full configuration
in memory and verifies the authenticated node UUID and MD system disk.
It validates the configuration in strict metal mode and asks Talos to
dry-run any changes without a reboot. Review the field names against the
repository diff. Values stay private. Investigate any unexpected
differences before applying.

After review, apply the full configuration and check the new credentials.

```zsh
make -C clusters/trust config-apply &&
  make -C clusters/trust smoke-test
```

Apply repeats the preview checks, skips an unchanged configuration and
reads back any changes after a no-reboot apply. If Talos rejects a change,
investigate before retrying. Use the [installation procedure](#apply-the-trust-install-configuration)
only for maintenance mode.

## Inspect ZFS storage

Run `make -C clusters/trust zfs-status` for a read-only report on pool
health, capacity, scrubs, resilvering, dataset usage, keys and snapshots.
Outside a Trust admin session, touch the YubiKey for the Talos identity.
After a reboot, [verify automatic import and unlock](#verify-trust-data-storage-after-a-reboot).

## Trust Pi rebuild checklist

| Situation | Procedure |
| --- | --- |
| Intact OS mirror | [Boot the installed Pi](#console-and-boot-verification). Keep its Kubernetes state. |
| One OS SSD failed | [Replace one RAID1 member](#replace-an-os-raid1-member). Preserve the survivor. |
| Reinstall on the same board | Start with [independent recovery](../../../../runbooks/trust-openbao-restore.md#prepare-independent-recovery) **before shutdown**. Verify the snapshot and retained claims. Keep Backup running and disconnect the data pair while the Pi is off. |
| Replacement board | Stop and verify its UUID. A different board needs a new KMS registration and key generation. Preserve the old board and wrapped key for disks that depend on them. The current helper targets the original registration. |

### Prepare the operator workstation

Use the [workstation setup](../../../../README.md#workstation-setup) from step 01
with the private records checkout at the reviewed pin.

### Prepare the coordinator

[Check the coordinator and authorize TLS if needed](01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener).
Require a working SSH identity, active TLS and both RPCs reporting locked
before opening a boot window.

<a name="talos-secrets-lifecycle-point-3"></a>

### Verify keys before a rebuild

Reuse the [Talos bootstrap identity](../../../../clusters/trust/README.md#talos-bootstrap-identity)
`homelab/v1/trust/talos/bootstrap/r1`, the [registered KMS key](01-main-coordinator.md#enroll-and-authorize-the-trust-pi-kms-key)
and the [original ZFS key](#install-the-trust-zfs-key-on-the-pi).
If a record is missing, recover it from the private repository or backup.
Never generate a replacement for existing disks.

Verify both wrapped keys with the YubiKey. Skip `zfs-key-verify` only
when [commissioning new storage](#commission-new-trust-storage) with no
previous data key.

```zsh
make -C clusters/trust kms-key-verify zfs-key-verify
```

## Console and boot verification

Keep the UEFI microSD inserted and the installer removed. Set both OS
SSDs ahead of PXE in UEFI. The [Pi firmware upgrade procedure](../../../../runbooks/talos-upgrade.md#raspberry-pi-firmware)
verified automatic selection of `Talos-v1.14.6.efi` on 2026-11-29.
UEFI identifies the USB adapters, so confirm the physical drive mapping.

For a cold boot, [prepare the coordinator](#prepare-the-coordinator)
and open the window immediately before powering on. For a planned reboot,
follow the same command with `make -C clusters/trust reboot`. If installation
already opened a window, skip to the console checks.

```zsh
make -C clusters/trust kms-window-open
```

Watch the console. If a reboot request loses its connection, inspect the
Pi before retrying. For `FailedPrecondition: KMS locked`, check
`make -C clusters/trust kms-window-status`, reopen with the original key
and let Talos retry. The window lasts at most one hour. Check early DNS
and time sync if unlock stalls.

Once both system volumes unlock, close the window and confirm zero time
remaining and an empty authorization list.

```zsh
make -C clusters/trust kms-window-lock kms-window-status
```

On an intact installation, keep the existing etcd database. [Verify the node](#verify-the-installed-node)
and [data mirror](#verify-trust-data-storage-after-a-reboot), then
[unseal OpenBao](../../../../runbooks/trust-openbao-initialize.md#unseal-and-verify) and run
`make -C clusters/trust smoke-test`. During a rebuild, return to the
installation or recovery step that requested the boot. Defer OpenBao
unseal and workload checks until the restore runbook calls for them.

## Prepare boot media

For an OS reinstall, reuse the working pftf/RPi4 v1.53 UEFI card. It sits
outside the mirror. [Prepare replacement firmware media](#replace-the-firmware-card)
only if needed. Use a separate USB disk for the Talos maintenance ISO.

The [early-network ISO](../../../../clusters/trust/talos/trust-cp1-early-network.schematic.yaml)
and [installed OS](../../../../clusters/trust/talos/trust-cp1-zfs.schematic.yaml)
both set the Pi's static address. The installed image also includes ZFS.
`make -C clusters/trust iso` verifies or downloads the pinned ARM64 ISO
alone. To write it, identify the whole USB device by model, size and serial
on the workstation and unmount all its partitions.

```zsh
lsblk -p -o NAME,SIZE,MODEL,SERIAL,TRAN,FSTYPE,MOUNTPOINTS
```

**This erases the selected USB disk.** The target verifies the ISO,
clears signatures with `sudo`, writes the image and compares the bytes.

```zsh
(
  printf 'Whole installer USB disk to erase: '
  read -r device && [[ -n "$device" ]] &&
    make -C clusters/trust iso-write DEVICE="$device"
)
```

Expect `ISO write and read-back verified`. With the Pi off, connect the
UEFI card, installer and **only the assigned OS SSDs**. Keep the Fanxiang
and Patriot data SSDs disconnected. Select the USB in UEFI Boot Manager.

### Pi installation preflight

Continue only when the console shows `10.10.0.10` in maintenance mode.
Use the trusted management path. Maintenance traffic is encrypted without
server authentication.

```zsh
(
  for resource in systeminformation disks discoveredvolumes
  do
    clusters/trust/bin/talosctl get "$resource" --insecure --nodes 10.10.0.10 -o yaml || exit 1
  done
)
```

- Match UUID `00d03115-0000-0000-1000-000089261f6e` and the exact
  Intenso and Silicon Power ATA links in the [OS selector](../../../../clusters/trust/talos/patches/nodes/trust-cp1/os-mirror.yaml)
  and [mirror assignments](../../../../docs/inventory.md#mirror-assignments). The
  [install selector](../../../../clusters/trust/talos/patches/nodes/trust-cp1/unattended-install.yaml)
  targets `md-name-talos:boot`. Stop on any mismatch or unexpected signatures.
- Check the early command line, `enabcm6e4ei0` at `10.10.0.10/24`, gateway
  and DNS `10.10.0.1`, time sync via `162.159.200.1` and KMS reachability.
  [Inspect the UKI](#verify-early-networking-in-the-installer) for a changed image.

Keep the KMS window locked. Validate the public render, then touch the
YubiKey to validate the full install configuration in memory.

```zsh
make -C clusters/trust validate install-config-validate
```

### Apply the Trust install configuration

**This starts unattended installation on the selected OS mirror.**
The helper checks the maintenance UUID, recovers the existing Talos
identity and strictly validates the exact bytes it sends. Confirm the
disk identities yourself before opening the window.

```zsh
make -C clusters/trust kms-window-open &&
  make -C clusters/trust install-config-apply
```

Watch for completion on the console. An acknowledgment confirms acceptance
only. If it is lost, check the console before retrying. Remove the installer
after installation and boot from the mirror with the UEFI card in place.
If the finished install stalls at `psci: CPU3: killed`, power-cycle with
the installer removed and the window still open. Follow the
[unlock and lock checks](#console-and-boot-verification).

### Kubernetes bootstrap and readiness

Confirm the OS mirror is healthy and both encrypted volumes are ready.
**Only for empty etcd**, bootstrap once with the existing Talos identity.
For an etcd restore, use the recovery path for that database instead.

```zsh
make -C clusters/trust bootstrap
```

### Verify the installed node

Once the API is up, use a [Trust admin shell](#open-an-admin-shell).

```zsh
talosctl read /proc/mdstat &&
  talosctl get volumestatus STATE -o yaml &&
  talosctl get volumestatus EPHEMERAL -o yaml &&
  kubectl get --raw=/readyz &&
  kubectl wait --for=condition=Ready node/trust-cp1 --timeout=5m &&
  kubectl -n kube-system get pods
```

Expect `[2/2] [UU]` with no recovery or resync, `ready` and `luks2` on
both volumes, `ok`, a Ready node and healthy system pods. Verify workload
DNS, pod-to-pod and ClusterIP networking. With the data disks still
disconnected, [reuse the original mirror](#reuse-the-encrypted-trust-data-mirror)
or [commission blank storage](#commission-new-trust-storage). With the
original disks connected, [verify the pool](#verify-trust-data-storage-after-a-reboot).

## Reuse the encrypted Trust data mirror

Keep the original Fanxiang and Patriot disconnected until the new OS
has the original key on encrypted `EPHEMERAL`. Preserve both members,
all child datasets and the old Raft volume. **Never wipe, repartition
or create a pool during recovery.**

### Install the Trust ZFS key on the Pi

With Kubernetes ready, confirm `trust-cp1` and the verified
`secrets/wrapped/trust-data-zfs-r1.json` record. Deliver the key, then
shut down cleanly.

```zsh
make -C clusters/trust zfs-key-install &&
  make -C clusters/trust shutdown
```

Authorize key recovery separately even in an admin shell. The temporary
receiver checks the encrypted mount and accepts the key over Kubernetes
exec stdin. Expect `PASS: root-only ZFS key verified on encrypted EPHEMERAL.`
and namespace deletion. The root-owned file `/var/lib/trust-zfs/keys/data.key`
must be mode `0600`. After interruption inspect `trust-zfs-key-*` and
rerun `zfs-key-install` to verify the existing file. Stop on a mismatch.

### Reconnect the original mirror

Wait for the Pi to halt and remove power. Reconnect both original data
SSDs by [ATA identity](../../../../docs/inventory.md#mirror-assignments). Open the
[KMS window and cold boot](#console-and-boot-verification). Lock the window
after unlock and [check the node](#verify-the-installed-node) again.

### Verify Trust data storage after a reboot

Before manual import or key loading, run the [read-only report](#inspect-zfs-storage).

```zsh
make -C clusters/trust zfs-status
```

Require `trust-data` and both members `ONLINE`, zero errors, and
`keystatus=available` on the encryption root. A successful command alone
does not establish pool health. If the pool or key is missing, stop.
Capture the report and console, check the ZFS extension, `/dev/zfs` and
[local key](#install-the-trust-zfs-key-on-the-pi) before any intervention.

On a rebuild or first commissioning, also check the [ZFS properties](#inspect-trust-zfs-properties-with-talos-debug)
below. Once infrastructure is installed, use `make -C clusters/trust smoke-test-infrastructure`
for routine verification.

### Inspect Trust ZFS properties with Talos debug

In a [Trust admin shell](#open-an-admin-shell), check the encryption root,
key location and effective compression with the pinned maintenance image.
Keep stdin open while `talosctl debug` runs.

```zsh
debug_image=$(make -s --no-print-directory python <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, str(Path("scripts").resolve()))
from homelab.talos.maintenance import python_image
print(python_image(Path("clusters/trust")))
PY
) &&
  talosctl debug --namespace cri \
    --args '/usr/sbin/chroot,/host,/usr/local/sbin/zfs,get,-r,"encryption,encryptionroot,keystatus,keylocation,compression",trust-data' \
    "$debug_image"
```

Require `aes-256-gcm`, encryption root `trust-data`, an available key
and root key location `file:///var/lib/trust-zfs/keys/data.key`. The
rebuilt Pi imported and unlocked this mirror automatically on 2026-12-08.
For production recovery, [continue with infrastructure and retained
Zot registration](../../../../runbooks/trust-openbao-restore.md#restore-infrastructure-and-register-zot)
before applying workloads.

## Deploy the platform

<a name="install-zfs-localpv"></a>

### Deploy Trust infrastructure

Once `trust-data` is online and unlocked, follow the [Trust infrastructure
runbook](../../runbooks/trust-opentofu-bootstrap.md) for one OpenTofu apply,
verification and encrypted state publication.

### Deploy Trust workloads

For a rebuild, return to [production recovery](#clean-reinstall-and-openbao-recovery)
before reattaching retained storage. For an update or a first deployment,
follow the [Trust workload runbook](trust-openbao.md). It covers one apply
for all releases, OpenBao setup, secret delivery and verification.

## Clean reinstall and OpenBao recovery

Use the [production OpenBao restore runbook](../../../../runbooks/trust-openbao-restore.md)
alongside the [Trust Pi rebuild checklist](#trust-pi-rebuild-checklist).
It covers independent recovery prerequisites, the retained ZFS pool and Zot
claim, a fresh Raft claim, and the order for restoring traffic and schedules.

On 2026-12-08 the operator restored production from a scheduled R2 snapshot
and verified unseal, restored workload data, a Zot image pull, Backup
Transit v1 and the KMS endpoint. A [Backup cold boot](03-backup.md#verify-backup-kms-after-trust-recovery)
confirmed both encrypted volumes unlocked through the recovered adapter.

## Replace an OS RAID1 member

1. Identify the replacement by its ATA link and byte capacity. Use at least
   128,035,676,160 bytes for the current pair. Inspect it on the workstation
   with `lsblk -b`, `/proc/mdstat` and `mdadm --examine`. If it auto-assembles
   an old array, verify it is the only member before stopping that workstation
   array. Clear the old superblock and disk signatures on the replacement
   using its exact ATA link, then verify `wipefs` lists no signatures.
2. Shut down Talos cleanly and cut power before swapping SSDs. Keep the removed
   member aside intact. With a Trust KMS window active, boot from the surviving
   member. Confirm the one-member array in `/proc/mdstat` and locate the
   replacement's exact ATA link and size with authenticated `talosctl get disks`.
3. Update the [OS mirror selector](../../../../clusters/trust/talos/patches/nodes/trust-cp1/os-mirror.yaml)
   to select the survivor and replacement by exact ATA link. Run
   `make -C clusters/trust render` and review the public diff. Only the failed
   member's link should change. [Preview and apply the full configuration](#reconcile-the-running-talos-configuration)
   with only the expected `RAIDArrayConfig boot.provisioning` change. The old
   member must already be absent. Wait for the rebuild before expecting the
   mirror smoke check to pass.
4. Wait for `/proc/mdstat` to show `[2/2] [UU]` with no recovery or resync.
   Shut down cleanly and boot the replacement alone with KMS authorized.
   Verify the degraded mirror, both encrypted volumes, API readiness and node
   readiness. Allow Kubernetes time to settle after Talos starts.
5. Shut down, reconnect the surviving original member and boot with KMS
   authorized. Verify `[2/2] [UU]` again with no rebuild in progress. Close
   any still-active KMS window after verification. Update the inventory and
   commit the selector and regenerated bundle together.

On 2026-11-17 the replacement booted alone, both system volumes unlocked
and the mirror rebuilt successfully. Use the [current assignments](../../../../docs/inventory.md#mirror-assignments)
for the pair installed during the later rebuild. [Unseal OpenBao](../../../../runbooks/trust-openbao-initialize.md#unseal-and-verify)
after boot and run the full smoke suite once the array is healthy.

## Replace the firmware card

Skip this section for a working UEFI card. The EEPROM must select SD
before USB so that EDK2 starts first. Its own boot order then selects
the OS disk.

### Prepare SD-first EEPROM boot

Only if SD-first boot needs restoring, use Raspberry Pi Imager on a spare
card. Choose **Raspberry Pi 4 → Misc utility images → Bootloader → SD Card
Boot**. This [resets EEPROM configuration](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#reflash-the-bootloader).
Power off, disconnect USB storage, insert the recovery card and power on.
Wait for green HDMI output and a steadily flashing activity LED. Power
off and remove the card. It can now be repurposed for UEFI.

### Partition and populate the firmware card

**This erases the entire selected card.** Disconnect unrelated removable
drives. Identify the whole card by model and size with
`lsblk -p -o NAME,SIZE,MODEL,SERIAL,TRAN,FSTYPE,MOUNTPOINTS` and unmount
its partitions. From the repository root, download and verify the
[v1.53 release ZIP](https://api.github.com/repos/pftf/RPi4/releases/tags/v1.53),
then confirm the card path twice. The [firmware layout](https://github.com/pftf/RPi4#installation)
uses a 512 MiB FAT32 partition on MBR.

```zsh
(
  set -e -o pipefail
  mkdir -p clusters/trust/boot
  cd clusters/trust/boot
  zip=RPi4_UEFI_Firmware_v1.53.zip
  curl -fL -o "$zip" "https://github.com/pftf/RPi4/releases/download/v1.53/$zip"
  echo "ca9973e2a7a546b3df871cfb7382e656829114b6dfa424f40dc67cc90a217d88  $zip" | sha256sum --check
  printf 'Whole firmware card to erase: '
  read -r card || exit 1
  [[ -b "$card" && "$(lsblk -dnro TYPE -- "$card")" == disk ]] || exit 1
  mounts=$(lsblk -nro MOUNTPOINTS -- "$card")
  [[ -z "$mounts" ]] || exit 1
  lsblk -p -o NAME,SIZE,MODEL,SERIAL,TRAN,FSTYPE -- "$card"
  printf 'Type the same path again to confirm erasure: '
  read -r confirm || exit 1
  [[ "$confirm" == "$card" ]] || exit 1
  sudo sfdisk --wipe always "$card" <<'EOF'
label: dos
size=512MiB, type=ef
EOF
  sudo partprobe "$card"
  sudo udevadm settle
  part=$(lsblk -lnpo NAME,TYPE -- "$card" | awk '$2 == "part" {print $1}')
  [[ -b "$part" ]] || exit 1
  sudo mkfs.vfat -F 32 -n PIUEFI "$part"
  mkdir -p pi-uefi-mount
  sudo mount "$part" pi-uefi-mount || exit 1
  trap 'sudo umount pi-uefi-mount || exit 1' EXIT
  sudo unzip "$zip" -d pi-uefi-mount || exit 1
  test -f pi-uefi-mount/RPI_EFI.fd && test -f pi-uefi-mount/config.txt || exit 1
  sync
)
```

Keep the full ZIP contents and original `config.txt`. Confirm unmount
before removing the card. With USB disks disconnected, HDMI and keyboard
attached, boot the card and press **Esc** at the Pi logo. Select ACPI
and disable **Limit RAM to 3 GB** under **Device Manager → Raspberry Pi
Configuration → Advanced Configuration**. Save and verify after a cold
boot. Power off before reconnecting the intended devices.

## Commission new Trust storage

**Only for two confirmed blank data SSDs with no previous pool or key.**
For existing storage, [reuse the mirror](#reuse-the-encrypted-trust-data-mirror).
Keep the data pair disconnected during the OS install.

### Enroll the Trust ZFS key

With the private submodule on clean, current `main`, run from the workstation.

```zsh
make -C clusters/trust zfs-key-enroll
```

Touch the YubiKey once to wrap and again to verify independent recovery
of the 32-byte key. If the record exists or the operation was interrupted,
stop and check `make -C clusters/trust zfs-key-verify`. [Push the ciphertext
and pin the private revision](../../../../docs/security/encrypted-record-storage.md#checkout-and-updates).
[Install the key and shut down](#install-the-trust-zfs-key-on-the-pi)
before attaching the new disks with power off.

### Create the encrypted Trust data mirror

[Boot with KMS](#console-and-boot-verification) and open a Trust admin
shell. Check the ZFS extension, `/dev/zfs`, both exact
[ATA identities](../../../../docs/inventory.md#mirror-assignments) and capacities
(128,035,676,160 bytes each). Stop for any existing pool, partition,
signature or ambiguous device.

```zsh
talosctl get disks -o yaml &&
  talosctl get discoveredvolumes &&
  make -C clusters/trust zfs-status
```

**This writes both data disks.** In a temporary privileged pod on
`trust-cp1` with the host mounted at `/host`, run the original manual
creation command once.

```sh
chroot /host zpool create -o ashift=12 -m none \
  -O encryption=aes-256-gcm -O keyformat=raw \
  -O keylocation=file:///var/lib/trust-zfs/keys/data.key \
  trust-data mirror \
  /dev/disk/by-id/ata-Fanxiang_S101_128GB_26060780625001902 \
  /dev/disk/by-id/ata-Patriot_P220_128GB_P220HHBB251201003962
```

Remove the temporary pod and [reboot with KMS](#console-and-boot-verification).
[Verify import and unlock](#verify-trust-data-storage-after-a-reboot)
before deploying infrastructure.

## Recover Trust data on the workstation

Quiesce consumers, cleanly export `trust-data` and power off the Pi before
moving the two data SSDs. Keep both OS disks in place. On a compatible
OpenZFS workstation, verify the [two ATA links](../../../../docs/inventory.md#mirror-assignments)
and their partition links. Import only this pool, read-only and unmounted,
under a temporary alternate root.

```zsh
altroot=$(mktemp -d) &&
  sudo zpool import -N -o readonly=on -R "$altroot" \
    -d /dev/disk/by-id/ata-Fanxiang_S101_128GB_26060780625001902-part1 \
    -d /dev/disk/by-id/ata-Patriot_P220_128GB_P220HHBB251201003962-part1 trust-data &&
  sudo zpool status -P trust-data &&
  sudo zfs list -r -o name,encryptionroot,keystatus,mountpoint trust-data
```

Confirm both members are online and the root key is unavailable. From
the homelab root with the workstation tools and private records ready,
load the original key from an anonymous memory file. The `-L` override
leaves the recorded key location intact.

```zsh
(
  set +x
  set -e
  sudo -v
  test "$(sudo -n zpool get -H -o value readonly trust-data)" = on
  test "$(sudo -n zpool get -H -o value altroot trust-data)" = "${altroot:?}"

  make python <<'PY'
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
from homelab.talos import bootstrap, config
import zfs_key

bootstrap.harden()
key = zfs_key.key_for("trust")
bootstrap.require_private_repository(root=zfs_key.ROOT, record=key.record)
unwrap = str(Path(sys.executable).with_name("homelab-unwrap"))
print("Touch the YubiKey for the original Trust ZFS key.", flush=True)
with config.memory_file(key.recover(unwrap)) as fd:
    subprocess.run(
        ["sudo", "-n", "zfs", "load-key", "-L", "file:///proc/self/fd/0", "trust-data"],
        stdin=fd, check=True,
    )
PY
)
```

In the same shell, select a filesystem under `trust-data` with a mountpoint
and inherited encryption. Enter its dataset name and inspect the read-only
mount under `$altroot`.

```zsh
printf 'Dataset to inspect: '
read -r dataset && [[ "$dataset" == trust-data/?* ]] &&
  [[ "$(sudo zfs get -H -o value encryptionroot "$dataset")" == trust-data ]] &&
  [[ "$(sudo zfs get -H -o value mountpoint "$dataset")" == "${altroot:?}"/* ]] &&
  sudo zfs mount -o ro "$dataset"
```

When finished, unmount and export before unplugging the drives.

```zsh
[[ "$dataset" == trust-data/?* ]] &&
  sudo zfs unmount "$dataset" &&
  sudo zpool export trust-data
```

## Trust installer schematic and ZFS

The [Trust OS schematic](../../../../clusters/trust/talos/trust-cp1-zfs.schematic.yaml)
includes the Pi's early network arguments and the `siderolabs/zfs` extension.
The [public node patches](../../../../clusters/trust/talos/patches/nodes/trust-cp1/zfs-module.yaml)
load the ZFS kernel module. The install targets use the digest-pinned ARM64
image for this schematic from [`talos/release.json`](../../../../clusters/trust/talos/release.json).

Only when changing the schematic, regenerate its ID from the reviewed YAML.

```zsh
make -C clusters/trust schematic-id SCHEMATIC=talos/trust-cp1-zfs.schematic.yaml
```

Image Factory returns the ID of its canonical representation. Commit the
generated `trust-cp1-zfs.schematic.id` alongside any schematic change. Use
the [shared Talos upgrade](../../../../runbooks/talos-upgrade.md) to roll out changes
to the installed image and update the reinstall pin after verification. If the
running node predates the ZFS module patch, [preview and apply the full
configuration](#reconcile-the-running-talos-configuration).

### Verify early networking in the installer

For a changed installer, use the digest-only ARM64 image under review as
`image`. This check uses Docker and `llvm-objcopy` to inspect the UKI
without running the installer.

```bash
(
  set -euo pipefail
  : "${image:?Set image to the ARM64 installer reference under review}"
  schematic=clusters/trust/talos/trust-cp1-zfs.schematic.yaml
  expected=$(sed -n 's/^    - \(ip=.*\)$/\1/p' "$schematic")
  test -n "$expected"
  work=$(mktemp -d)
  container=
  trap 'if test -n "$container"; then docker rm "$container" >/dev/null; fi; rm -rf -- "$work"' EXIT

  docker pull --platform linux/arm64 "$image"
  container=$(docker create --platform linux/arm64 "$image")
  docker cp "$container:/usr/install/arm64/vmlinuz.efi" "$work/vmlinuz.efi"
  llvm-objcopy --dump-section ".cmdline=$work/cmdline" \
    "$work/vmlinuz.efi" "$work/copied.efi"
  tr -d '\000' < "$work/cmdline" | tr ' ' '\n' | grep -Fx -- "$expected"
)
```

## Follow-up work

- [ ] Evaluate Talos [RegistryMirrorConfig](https://docs.siderolabs.com/talos/v1.14/configure-your-talos-cluster/images-container-runtime/pull-through-cache),
  including upstream selection, pre-seeding, fallback and Trust bootstrap
  recovery. Decide whether other clusters share Trust's Zot or run their
  own instances.
- [ ] Install [lightweight monitoring collectors](../../../../docs/clusters.md#central-monitoring)
  after Pi's central monitoring stack is available.
