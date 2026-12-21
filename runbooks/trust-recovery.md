# Recover Trust

## Trust Pi rebuild checklist

| Situation | Procedure |
| --- | --- |
| Intact OS mirror | [Boot the installed Pi](trust.md#console-and-boot-verification). Keep its Kubernetes state. |
| One OS SSD failed | [Replace one RAID1 member](#replace-an-os-raid1-member). Preserve the survivor. |
| Reinstall on the same board | Start with [independent recovery](trust-openbao-restore.md#prepare-independent-recovery) **before shutdown**. Verify the snapshot and retained claims. Keep Backup running and disconnect the data pair while the Pi is off. |
| Replacement board | Stop and verify its UUID. A different board needs a new KMS registration and key generation. Preserve the old board and wrapped key for disks that depend on them. The current helper targets the original registration. See the [replacement hardware drill](../.worklog/todo/2-nice-to-have/recover-trust-hardware-loss.md). |

For a same-board reinstall, use [production recovery](trust-openbao-restore.md)
to control shutdown, data protection, storage and restore. When it calls for
the [installer](../docs/installation/02-trust.md#prepare-boot-media), **skip
first enrollment**. Validate the existing identity and stop after node
verification. Keep the original data pair disconnected until key delivery.

<a name="talos-secrets-lifecycle-point-3"></a>

### Verify keys before a rebuild

Reuse the [Talos bootstrap identity](../clusters/trust/README.md#talos-bootstrap-identity)
`homelab/v1/trust/talos/bootstrap/r1`, the [registered KMS key](main-coordinator.md#enroll-and-authorize-the-trust-pi-kms-key)
and the [original ZFS key](../docs/installation/02-trust.md#install-the-trust-zfs-key-on-the-pi).
If a record is missing, recover it from the private repository or backup.
Never generate a replacement for existing disks.

Verify both wrapped keys with the YubiKey. Skip `zfs-key-verify` only
when [commissioning new storage](../docs/installation/02-trust.md#commission-new-trust-storage) with no
previous data key.

```zsh
make -C clusters/trust kms-key-verify zfs-key-verify
```

## Reuse the encrypted Trust data mirror

Keep the original Fanxiang and Patriot disconnected until the new OS
has the original key on encrypted `EPHEMERAL`. Preserve both members,
all child datasets and the old Raft volume. **Never wipe, repartition
or create a pool during recovery.**

[Install the verified key and shut down](../docs/installation/02-trust.md#install-the-trust-zfs-key-on-the-pi).
Skip key enrollment and pool creation.

### Reconnect the original mirror

Wait for the Pi to halt and remove power. Reconnect both original data
SSDs by [ATA identity](../docs/inventory.md#mirror-assignments). Open the
[KMS window and cold boot](trust.md#console-and-boot-verification). Lock the window
after unlock and [check the node](../docs/installation/02-trust.md#verify-the-installed-node) again.

[Verify automatic import and key availability](trust.md#verify-trust-data-storage-after-a-reboot).
Return to [infrastructure and retained Zot registration](trust-openbao-restore.md#restore-infrastructure-and-register-zot)
before applying workloads.

## Clean reinstall and OpenBao recovery

Use the [production OpenBao restore runbook](trust-openbao-restore.md)
alongside the [Trust Pi rebuild checklist](#trust-pi-rebuild-checklist).
It covers independent recovery prerequisites, the retained ZFS pool and Zot
claim, a fresh Raft claim, and the order for restoring traffic and schedules.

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
3. Update the [OS mirror selector](../clusters/trust/talos/patches/nodes/trust-cp1/os-mirror.yaml)
   to select the survivor and replacement by exact ATA link. Run
   `make -C clusters/trust render` and review the public diff. Only the failed
   member's link should change. [Preview and apply the full configuration](trust.md#reconcile-the-running-talos-configuration)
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

[Unseal OpenBao](trust-openbao-initialize.md#unseal-and-verify) after boot
and run the full smoke suite once the array is healthy.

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

## Recover Trust data on the workstation

Quiesce consumers, cleanly export `trust-data` and power off the Pi before
moving the two data SSDs. Keep both OS disks in place. On a compatible
OpenZFS workstation, verify the [two ATA links](../docs/inventory.md#mirror-assignments)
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
