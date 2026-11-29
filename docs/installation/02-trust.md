# 02 - Trust

Trust is a single-node Talos cluster on `k8s-aux` (VLAN 10). The Pi
`trust-cp1` uses `10.10.0.10/24`. Its encrypted system volumes unlock
through the independent coordinator KMS on `ups-aux` (`10.10.0.5`).
See the [hardware inventory](../inventory.md#trust) and the
[coordinator runbook](01-main-coordinator.md).

## Current position

- Encrypted boot from both OS mirror members, locked and same-boot KMS
  recovery, and single-member boot were verified. Kubernetes and workload
  networking were verified. See the [bootstrap results](../experiments/trust/bootstrap-notes.md).
- Trust runs [cert-manager](trust-cert-manager.md), [MetalLB](trust-metallb.md),
  [OpenBao](trust-openbao-network.md), [External Secrets](trust-workload-secrets.md),
  [Zot](trust-zot.md), [the Backup KMS adapter](trust-talos-kms.md), and
  [Headlamp](trust-headlamp.md). Headlamp node metrics were verified on
  2026-11-28. The [staging certificate publication check](trust-cert-manager.md#cross-cluster-certificate-delivery)
  advanced the OpenBao KV entry after reissuance.
- The manual R2 backup and isolated Raft restore passed on 2026-11-22.
  Both CronJobs are enabled. Verify recovery from a scheduled backup during
  the [clean reinstall](#clean-reinstall-and-openbao-recovery).
- [Backup's first encrypted cold boot](03-backup.md#first-encrypted-boot)
  successfully used Trust's KMS adapter. Finish Trust before resuming
  Backup. Garage certificate delivery and the Pi and Metal adapter rollouts
  are still pending.

## Trust Pi rebuild checklist

| Situation | Recovery path |
| --- | --- |
| Installed OS mirror is intact | Restore coordinator TLS, open the window with the existing node key, and boot from the mirror with its existing Kubernetes state. |
| One OS SSD failed | Follow [Replace an OS RAID1 member](#replace-an-os-raid1-member). |
| Reinstalling Talos on the same Pi | Preserve the data disks, verify the hardware UUID, and recover the existing Trust Talos identity and KMS node key. Follow the fresh-OS sequence below. |
| Replacing the Pi board | Verify the new UUID, update the registration, and enroll a distinct key generation. Retain the old wrapped key and board for disks that depend on the old UUID. The existing enrollment helper targets the original registration. |

1. Check out the reviewed repository revision. Set up the operator workstation
   as described below and verify the coordinator's TLS, time, and DNS.
2. Identify the two OS SSDs and preserve the separate ZFS pair. Prepare the
   [UEFI card and installer](#prepare-boot-media), boot to maintenance mode,
   and complete the [installation preflight](#pi-installation-preflight).
3. [Apply the install configuration](#apply-the-trust-install-configuration)
   with a fresh KMS window. After installation finishes, remove the USB
   installer and boot with the UEFI microSD and both OS SSDs attached.
4. [Verify the mirror and bootstrap Kubernetes](#kubernetes-bootstrap-and-readiness),
   then close the KMS window. Restore ZFS and the platform components in
   the order described under [Clean reinstall and OpenBao recovery](#clean-reinstall-and-openbao-recovery).

### Prepare the operator workstation

Run from the homelab checkout on the Linux workstation.

```sh
git submodule update --init -- tools/homelab-hsm secrets/wrapped
make -C support/hsm tools
make -C clusters/trust tools tofu-tools
```

Before using the coordinator or opening the Trust KMS window, load the
[coordinator SSH key](../../runbooks/coordinator-ssh-key.md#load-before-management-operations)
into the workstation's local SSH agent if it is missing or expired.

```sh
make -C support/ups ssh-key-load
```

Restore `ups-aux` using the [coordinator runbook](01-main-coordinator.md).
After a coordinator service restart, reauthorize the listener with
`kms-tls-authorize`. Check the locked TLS listener and the existing node key.

```sh
make -C support/ups kms-tls-check HOST=ups-aux
make -C clusters/trust kms-key-verify
```

The coordinator's TLS state, the node's KMS key, and the Trust Talos
bootstrap identity have independent recovery paths. Verify the private
wrapped-record checkout and use the [existing Trust identity](#talos-secrets-lifecycle-point-3).

## Prepare boot media

Trust boots SD-first through the pinned pftf/RPi4 v1.53 UEFI firmware.
Keep the firmware microSD inserted for both installation and normal operation.
It sits outside the OS mirror. Use a separate USB device for the Talos ISO.
Identify the firmware card, USB installer, and SSDs by their hardware
identifiers before writing anything. See the [mirror assignments](../inventory.md#mirror-assignments).

### Prepare SD-first EEPROM boot

The Pi EEPROM bootloader must select SD before USB so that EDK2 runs before the disk bootloader. EEPROM boot order and EDK2's subsequent OS boot order are separate settings.

If SD-first boot is already configured, skip this step. Otherwise, on the workstation, use Raspberry Pi Imager with a spare card:

1. Select Raspberry Pi 4, then **Misc utility images → Bootloader → SD Card Boot**.
2. Write the recovery card.
3. Power off the Pi, disconnect USB disks, insert the recovery card, and power on.
4. Wait for a green HDMI screen and a steadily flashing activity LED.
5. Power off and remove the card.

This resets the EEPROM bootloader configuration. The recovery card may then be reformatted for UEFI. See the [Raspberry Pi bootloader recovery instructions](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#reflash-the-bootloader).

### Download firmware on the Linux workstation

Use the release ZIP, not GitHub's source archive. Trust uses firmware v1.53. From the repository root, create an ignored working directory;
run the firmware download and card-preparation commands from that directory.

```bash
mkdir -p clusters/trust/boot
cd clusters/trust/boot
```

```bash
curl -fL -o RPi4_UEFI_Firmware_v1.53.zip \
  https://github.com/pftf/RPi4/releases/download/v1.53/RPi4_UEFI_Firmware_v1.53.zip

echo 'ca9973e2a7a546b3df871cfb7382e656829114b6dfa424f40dc67cc90a217d88  RPi4_UEFI_Firmware_v1.53.zip' \
  | sha256sum --check
```

The checksum comes from the [release asset metadata](https://api.github.com/repos/pftf/RPi4/releases/tags/v1.53) rechecked on 2026-11-08; proceed only if verification succeeds.

### Partition and populate the firmware card

Requires Linux tools: `curl`, `sha256sum`, `lsblk`, `sfdisk`, `partprobe`, `udevadm`, `mkfs.vfat`, `mount`, and `unzip`.

**The partitioning and formatting commands erase the selected card.** Identify it by model and size, and unmount every mounted partition on that card before continuing:

```bash
lsblk -p -o NAME,SIZE,MODEL,TRAN,FSTYPE,MOUNTPOINTS
```

Replace both placeholders with the whole SD device and its first partition. For a built-in reader, these may be `/dev/mmcblk0` and `/dev/mmcblk0p1`.

```bash
sd_device=/dev/sdX
sd_partition=/dev/sdX1
```

Run these blocks one at a time, stopping on any error. Create an MBR table with a 512 MiB FAT32 partition of type `0xef`, following the [pftf preparation instructions](https://github.com/pftf/RPi4#installation):

```bash
sudo sfdisk --wipe always "$sd_device" <<'EOF'
label: dos
start=2048, size=1048576, type=ef
EOF

sudo partprobe "$sd_device"
sudo udevadm settle
sudo mkfs.vfat -F 32 -n PIUEFI "$sd_partition"
```

Extract the complete archive at the root of the FAT partition:

```bash
mkdir -p pi-uefi-mount
sudo mount "$sd_partition" pi-uefi-mount
sudo unzip RPi4_UEFI_Firmware_v1.53.zip -d pi-uefi-mount

ls -l pi-uefi-mount
test -f pi-uefi-mount/RPI_EFI.fd
test -f pi-uefi-mount/config.txt

sync
sudo umount pi-uefi-mount
```

Both file checks must succeed. Preserve the archive's filenames, directories, and `config.txt`; do not replace it with the Talos overlay's configuration. The ZIP is extracted onto a filesystem, not flashed as a disk image.

### Boot the Trust installer

1. With the firmware card inserted and USB storage disconnected, power on
   with HDMI and keyboard attached. Press **Esc** at the Raspberry Pi logo
   to enter UEFI setup. Use ACPI and disable **Limit RAM to 3 GB** under
   **Device Manager → Raspberry Pi Configuration → Advanced Configuration**.
   Save and verify after a cold boot. This Trust Pi previously reported
   memory TOTAL `7748` with working Ethernet and all four SSDs detected.
2. Use the pinned Talos release from [versions.yaml](../../clusters/trust/versions.yaml)
   and register the [early-network schematic](../../clusters/trust/talos/experiments/trust-cp1-early-network.schematic.yaml) to obtain the ARM64 ISO schematic ID.
   Keep the installer and read-back checks under the ignored
   `clusters/trust/boot/` directory.

   ```sh
   make -C clusters/trust schematic-id SCHEMATIC=talos/experiments/trust-cp1-early-network.schematic.yaml
   ```

   Download `https://factory.talos.dev/image/<schematic-id>/<talos-release>/metal-arm64.iso`.
   For the original install, the schematic ID was
   `c388d7fe0077e7d054f4a4d76fe7bb0a7fba9741b0ad2569be0a410b2c54f940`.
   This ISO provides the maintenance environment. The install target combines
   the [RAID1 disk selection](../../clusters/trust/talos/experiments/trust-cp1-raid1.yaml)
   with the ZFS-enabled installer pinned in
   [`talos/release.json`](../../clusters/trust/talos/release.json).
   Write the ISO to the identified USB installer and compare its bytes
   against the downloaded image over the image length.
3. Connect only the assigned OS SSDs and the installer. Select the USB ISO
   in UEFI Boot Manager. The console should show maintenance mode at
   `10.10.0.10`. The generic discovery ISO used during the original
   experiment booted with DHCP. The custom installer carries the early
   network arguments required for KMS.

### Pi installation preflight

The [RAID1 install patch](../../clusters/trust/talos/experiments/trust-cp1-raid1.yaml) selects the Intenso and Silicon Power SSDs by their
exact ATA links, then installs to `md-name-talos:boot`. Keep the Fanxiang
and Patriot ZFS members disconnected during installation. Repeat read-only
disk discovery after hardware or adapter changes.

Verify the kernel command line, address, time sync and KMS reachability in
maintenance mode. The [early-network schematic](../../clusters/trust/talos/experiments/trust-cp1-early-network.schematic.yaml) configures `enabcm6e4ei0` with
`10.10.0.10/24`, gateway and resolver `10.10.0.1`, and the tested early
NTP address `162.159.200.1`. The installed image must also carry those
arguments. For a changed installer, repeat the [UKI inspection](../experiments/trust/bootstrap-notes.md#verify-the-installer-boot-arguments)
with the current image and schematic.

```sh
make -C clusters/trust validate
make -C clusters/trust install-config-validate
```

Touch the YubiKey for the second command to recover the existing Talos
identity. It validates the full install configuration in memory. Leave the
KMS window closed during local validation. A successful preflight leaves the
node in maintenance mode until the install apply.

### Apply the Trust install configuration

Use the custom USB ISO already tested in maintenance mode at `10.10.0.10`.
Keep the Pi console visible. The apply target checks the reported maintenance
UUID against the enrollment, recovers the existing Talos identity, then
assembles and strictly validates the config before sending those same bytes.
The maintenance API uses encrypted transport without server authentication;
use the trusted management path to the Pi. The UUID check helps catch a
wrong target.

Open a fresh KMS window immediately before applying:

```bash
make -C clusters/trust kms-window-open &&
  make -C clusters/trust install-config-apply
```

The apply starts the unattended installation on the assigned OS mirror.
A successful apply acknowledgment means Talos accepted the config. Watch the
console for installation completion. If acknowledgment is missing, inspect the
console before retrying because the installer may already be running.

After installation completes, boot from the mirror with the USB installer
removed and the UEFI card in place. Keep a valid KMS window for that boot.
Verify that Talos boots at the planned address and opens both encrypted system
volumes. Close the KMS window after verification. Kubernetes bootstrap is the
following milestone.

### Kubernetes bootstrap and readiness

After the USB installer is removed, verify that the Pi boots from the OS
mirror with the original UEFI card in place. If installation finished and
the reboot stopped at `psci: CPU3: killed`, the verified recovery was to
power-cycle the Pi with the installer removed. Keep the KMS window open
for the cold boot. If Talos reports `FailedPrecondition: KMS locked`,
authorize the existing key and allow Talos to retry. Early DNS failures
can also resolve on retry.

Using authenticated Talos administration, check `/proc/mdstat` for
`[2/2] [UU]`. Check `volumestatus` for ready LUKS2 `STATE` and
`EPHEMERAL`. For empty etcd, issue a short-lived Trust Talos client
from the existing wrapped identity and run the following once with that
in-memory client. If restoring existing Kubernetes state, choose the
etcd recovery procedure before bootstrapping.

```sh
talosctl bootstrap --endpoints 10.10.0.10 --nodes 10.10.0.10
```

Confirm `/readyz`, node readiness, all `kube-system` pods, workload DNS, and
pod-to-pod and ClusterIP networking. The `trust-kubectl` Make target
recovers a Kubernetes client in memory.

```sh
make -C clusters/trust trust-kubectl KUBECTL_ARGS='get nodes -o wide'
make -C clusters/trust kms-window-lock
```

Check that the KMS window has zero remaining time and an empty
authorization list. See the [original boot and bootstrap results](../experiments/trust/bootstrap-notes.md#installed-pi-cold-boot-and-encrypted-unlock-2026-11-15).

### Replace an OS RAID1 member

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
3. Create a public patch containing only the existing `RAIDArrayConfig` named
   `boot`, with `provisioning.volumeSelector.match` selecting the survivor
   and the replacement by exact ATA link. Use authenticated
   `talosctl patch machineconfig --mode no-reboot --dry-run --patch-file <patch>`
   against `trust-cp1`. Confirm the diff changes only the failed member's link,
   then repeat without `--dry-run`. The old member should already be physically
   absent; changing the selector alone does not remove an attached member.
4. Wait for `/proc/mdstat` to show `[2/2] [UU]` with no recovery or resync.
   Shut down cleanly and boot the replacement alone with KMS authorized.
   Verify the degraded mirror, both encrypted volumes, API readiness and node
   readiness. Allow Kubernetes time to settle after Talos starts.
5. Shut down, reconnect the surviving original member and boot with KMS
   authorized. Verify `[2/2] [UU]` again with no rebuild in progress. Close
   any still-active KMS window after verification. Update the inventory and
   the checked-in RAID selector to match the live configuration.

**Verified on 2026-11-17.** The replacement Silicon Power SSD
(`WWDD250221070002136`) had the same byte capacity as the removed
`WWDD241210062007013` drive. Old RAID 1.0 and GPT/PMBR signatures were
cleared on the workstation. The Pi booted from the Intenso with the spare
attached, and the live selector patch was accepted without a reboot.
The replacement joined the array and rebuilt. On its own it reported
`[2/1] [_U]`, both encrypted volumes ready, API `/readyz` returning `ok`,
and eventually `trust-cp1` and all seven system pods ready. After the
Intenso was reconnected, the final rebuild finished with RAID metadata
1.0, `[2/2] [UU]`, and no recovery line.

### Talos secrets lifecycle (Point 3)

The durable authority is `homelab/v1/trust/talos/bootstrap/r1` in the private
wrapped-record submodule. Recover the same Talos identity for installs, repairs,
and credential issuance. Initialization is for a deliberately new identity.
See the [Trust operator entry points](../../clusters/trust/README.md#talos-bootstrap-identity)
and the [administration policy](../security/security.md#trust-administration-credentials).
The public render omits the secret-bearing machine configuration. Use
`install-config-validate` and `install-config-apply` to assemble it in memory.

## Install the Trust ZFS extension

The reinstall target already uses the ZFS-enabled installer. On an existing
node originally installed with the base schematic, use the [ZFS schematic](../../clusters/trust/talos/experiments/trust-cp1-zfs.schematic.yaml)
to add `siderolabs/zfs` and retain the Pi's verified early network argument.
Regenerate the schematic ID and the pinned ARM64 installer reference from the homelab root:

```sh
make -C clusters/trust installer-image \
  SCHEMATIC=talos/experiments/trust-cp1-zfs.schematic.yaml
```

The target registers the public schematic with Image Factory and writes the
returned ID beside it in `trust-cp1-zfs.schematic.id`. Image Factory hashes
its canonical representation, so a SHA-256 of the source file can differ.
It reads the Talos release from `versions.yaml`, selects the Linux ARM64
manifest, verifies its SHA-256, and writes the digest-only reference to
`trust-cp1-zfs.schematic.arm64.image`. Talos v1.14.5 pulls an image specified
with both tag and digest under the digest-only name, then fails to find it
under the original name in containerd. If that reference changes, inspect
the new installer UKI before upgrading.

The original migration used the same Talos v1.14.5 release for an in-place
upgrade of the installed OS mirror.

Before upgrading, confirm the mirror shows `[2/2] [UU]` with no rebuild
in progress, and that Kubernetes is healthy. Keep the UEFI microSD and
both OS SSDs attached, and the USB installer removed. Verify a fresh KMS
window is active for `trust-cp1` before starting the upgrade. Keep the
console visible through the single-node outage.

Once the running Trust node has the ZFS schematic and the normal systemd-boot
entry, use the [shared Talos upgrade runbook](../../runbooks/talos-upgrade.md)
for subsequent upgrades. The initial extension installation uses the reviewed
ARM64 image from the preceding step and the in-memory Talos admin client:

```sh
image=$(cat clusters/trust/talos/experiments/trust-cp1-zfs.schematic.arm64.image) &&
  talosctl upgrade --endpoints 10.10.0.10 --nodes 10.10.0.10 \
    --image "$image" \
    --reboot-mode powercycle
```

Preserve the existing `EPHEMERAL` volume during routine upgrades. With pinned
Talos v1.14.5, use the standard in-place upgrade above. The deprecated
`--preserve` flag applies only to the legacy upgrade API. Check the flags
again when changing Talos versions. After the ZFS pool is in service, verify
its local key file and pool readiness after each upgrade. If a reset or
reinstall removes `EPHEMERAL`, restore the key from the existing wrapped
record before importing and unlocking the data pool.

The power-cycle reboot mode bypasses kexec. If the command loses its
connection, inspect the console and node state before retrying. After
boot, verify the installed command line, both encrypted volumes, and
mirror and Kubernetes readiness.

Confirm `talosctl get extensions` lists ZFS before adding the public
[ZFS module document](../../clusters/trust/talos/experiments/trust-cp1-zfs-module.yaml).
Apply that document to the live machine configuration via authenticated
`talosctl patch machineconfig`, starting with a dry run. If Talos requires
a reboot for the module change, keep the same boot prerequisites and
verify `/dev/zfs` after reboot. The extension and module smoke check is
complete when ZFS is loaded and the node is healthy. Then lock the KMS
window. Pool creation and key installation are separate steps.

### Console and boot verification

Open the Trust KMS window before rebooting. With the UEFI microSD and both
OS SSDs attached and the USB installer removed, run from the workstation:

```sh
make -C clusters/trust reboot
```

Touch the YubiKey to issue the Talos client in memory. The command requests a
power-cycle reboot and returns when Talos accepts it. Watch the console and
press **Esc** at the Raspberry Pi logo to enter UEFI setup. If the request
loses its connection, check the console before retrying.

Configure and test the Pi's UEFI boot order with both OS SSDs ahead of PXE.
A controlled v1.14.5 reinstall showed that the installer updated the EFI
default and timeout in the running OS, then the Pi restored both previous
values across a firmware reboot. See the [Pi upgrade flow](../../runbooks/talos-upgrade.md#raspberry-pi-firmware)
for the on-disk preference and post-boot checks. The on-disk handoff
still needs live validation.

### Enroll the Trust ZFS key

Recover and verify the existing `trust-data` key with
`make -C clusters/trust zfs-key-verify` before reconnecting an existing
mirror. Enroll a key only when deliberately creating a new pool. Initialize the private wrapped-record submodule and
connect the YubiKey, then run:

```sh
make -C clusters/trust zfs-key-enroll
```

Touch the YubiKey when prompted for wrapping and again for independent
recovery. The helper checks that the recovered 32 bytes match the generated
bytes in memory. The wrapped record is
`secrets/wrapped/trust-data-zfs-r1.json`. If it already exists or enrollment
was interrupted after publication, use `make -C clusters/trust zfs-key-verify`
to recover the existing record and check its length. Commit and push the
ciphertext in the private submodule and update the parent pointer before
using the key. These commands work independently of the Pi and OpenBao.

### Install the Trust ZFS key on the Pi

With `trust-cp1` ready, the private submodule initialized, and the YubiKey
connected, run from the homelab root:

```sh
make -C clusters/trust zfs-key-install
```

Touch the YubiKey for the Talos admin identity and again for the enrolled ZFS
key. A temporary receiver pod on `trust-cp1` mounts only
`/var/lib/trust-zfs/keys` from the host. The receiver checks the mount against
the LUKS2 `EPHEMERAL` mapper before accepting bytes and repeats that check
during delivery. The key travels over authenticated Kubernetes exec stdin.
The process arguments contain the public receiver code and action name;
the key bytes are supplied through a separate stdin pipe.
The helper creates the file without replacing an existing entry, verifies
root ownership and mode `0600`, and accepts an existing file only if the bytes
and metadata match. It deletes the temporary namespace after the operation.

Expect `PASS: root-only ZFS key verified on encrypted EPHEMERAL.` and namespace
deletion. If the command is interrupted, inspect the temporary
`trust-zfs-key-*` namespace and rerun installation to verify the file. Keep
the wrapped record for recovery after an OS rebuild.

### Create the encrypted Trust data mirror

Use this only when creating a new pool. For a reinstall with existing
data disks, import and unlock the original pool using the original key.

On 2026-11-18, Talos reported both assigned data SSDs at 128,035,676,160
bytes with no discovered partitions or volume signatures. The operator
created the pool manually from a temporary privileged pod on `trust-cp1`
with the Talos host mounted at `/host`. Run pool creation only for the
initial setup of these assigned disks.

```sh
chroot /host zpool create -o ashift=12 -m none \
  -O encryption=aes-256-gcm -O keyformat=raw \
  -O keylocation=file:///var/lib/trust-zfs/keys/data.key \
  trust-data mirror \
  /dev/disk/by-id/ata-Fanxiang_S101_128GB_26060780625001902 \
  /dev/disk/by-id/ata-Patriot_P220_128GB_P220HHBB251201003962
```

### Verify Trust data storage after a reboot

Open the Trust KMS window and reboot into the ZFS-enabled EFI entry. Once
`trust-cp1` returns, check `zpool status -P trust-data` and
`zfs get keystatus,keylocation trust-data` before manually loading the key.
Pool import and key availability are separate checks. The extension runs
`zpool import -fal`, and OpenZFS documents `-l` in terms of datasets it
attempts to mount. Record the observed behavior with the root mountpoint
set to `none`. Close the Trust KMS window after the node has recovered.

### Recover Trust data on the workstation

Export the pool cleanly and power off the Pi before moving the data SSDs.
Identify both members by their [ATA IDs](../inventory.md#mirror-assignments).
Use a workstation with compatible OpenZFS. Substitute the existing dataset
you intend to inspect for the historical fixture in the example below.

Run from the homelab root with the private wrapped-record submodule and the
HSM tools available. First import only `trust-data` with
`zpool import -N -o readonly=on -R <temporary-altroot>` and the two verified
ATA partition links. The example loads the original raw
key from an anonymous memory file passed as standard input to `zfs load-key`.
The `-L` override applies only to that invocation. ZFS mounts the dataset
under the alternate root.

```sh
(
  set +x
  set -e
  sudo -v
  test "$(sudo -n zpool get -H -o value readonly trust-data)" = on

  "${HSM_VENV:-$HOME/.local/share/homelab/venvs/hsm}/bin/python" -I -B - <<'PY'
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import trust_talos_recovery as recovery
import trust_zfs_key as zfs_key

recovery.secrets.harden()
recovery.secrets.require_private_repository(record=zfs_key.RECORD)
unwrap = str(Path(sys.executable).with_name("homelab-unwrap"))
print("Touch the YubiKey to recover the original Trust ZFS key.", flush=True)
with recovery.config.memory_file(zfs_key.recover(unwrap)) as fd:
    subprocess.run(
        ["sudo", "-n", "zfs", "load-key", "-L", "file:///proc/self/fd/0", "trust-data"],
        stdin=fd, check=True,
    )
PY

  sudo -n zfs mount -o ro trust-data/recovery-check
)
```

After reading the dataset, unmount it and export the pool before unplugging
the drives.

```sh
sudo zfs unmount trust-data/recovery-check &&
  sudo zpool export trust-data
```

### Inspect Trust ZFS properties with Talos debug

Use authenticated `talosctl debug` to run the installed ZFS tool for one-off
host checks. The standard debug
container exposes the host under `/host`, so the check needs only the Talos
admin identity and a pinned debug image.

The following command uses the current Trust Talos credentials and the
pinned image referenced by `scripts/trust_zfs_key_install.py` as
`debug_image`. Keep the input stream open through command completion when
calling it from a non-interactive wrapper.

```sh
talosctl --endpoints 10.10.0.10 --nodes 10.10.0.10 debug --namespace cri \
  --args '/usr/sbin/chroot,/host,/usr/local/sbin/zfs,get,-r,compression,trust-data' \
  "$debug_image"
```

### Install ZFS LocalPV

After ZFS is online, follow the [Trust infrastructure runbook](../../runbooks/trust-opentofu-bootstrap.md)
for the encrypted infrastructure state, control-plane workload scheduling
and the infrastructure plan. Apply the infrastructure root before the
workload root. `trust-zfs-retain` uses ZFS datasets on `trust-data`,
inherits encryption, uses `compression=lz4`, and retains volumes when
claims are deleted. Check the [retention test instructions](../../runbooks/trust-opentofu-bootstrap.md#5-verify-the-production-retention-policy)
when changing this configuration.

## Clean reinstall and OpenBao recovery

The clean reinstall is pending. Merge the remaining cleanup and refactors
into `main`, then record the exact `main` commit used for the rebuild.

1. **Before wiping Trust**, finalize the production restore procedure below,
   identify a completed scheduled backup, and
   record the restic snapshot ID and Raft digest. Verify that the read-only
   R2 credential, restic password, original OpenBao unseal and recovery
   material, wrapped Talos and KMS records, and encrypted OpenTofu state can
   be recovered independently of Trust. Keep the encrypted copies and
   previous state revisions available. During the outage, Backup's KMS
   endpoint is unavailable, so account for any Backup reboot.
2. Reinstall using the [Trust Pi rebuild checklist](#trust-pi-rebuild-checklist).
   Preserve the ZFS data disks. After installing the ZFS extension and
   recovering the original pool key, import the existing pool without
   creating a new one. Decide how to handle retained Raft datasets before
   deploying OpenBao.
3. Restore and review the encrypted state for both OpenTofu roots, then
   plan infrastructure before [workloads](trust-openbao.md#plan-and-apply).
   Review the plans against the rebuilt API and retained storage before
   applying. Resolve missing Kubernetes objects or retained PV identity
   mismatches before using the workload plan.
4. Restore the selected Raft snapshot into fresh OpenBao using its
   corresponding version and original unseal material. Production restore
   ordering and commands still need to be finalized before the wipe.
   The [isolated restore procedure](trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
   and the [emergency recovery guide](../emergency-recovery-guide.md#restore-trust-and-openbao)
   document the available checks and prerequisites.
5. Record the restored snapshot ID, Raft digest and sealed state. Unseal
   OpenBao and verify representative recovered data, workload secret
   access, required Transit key versions, and the Backup KMS endpoint.
   Record the results before resuming the Backup installation.

## Follow-up work

- [ ] Prepare and verify the clean reinstall and scheduled R2 recovery procedure.
- [ ] Evaluate Talos [RegistryMirrorConfig](https://docs.siderolabs.com/talos/v1.14/configure-your-talos-cluster/images-container-runtime/pull-through-cache),
  including upstream selection, pre-seeding, fallback and Trust bootstrap
  recovery. Decide whether other clusters share Trust's Zot or run their
  own instances.
- [ ] Install [lightweight monitoring collectors](../clusters.md#central-monitoring)
  after Pi's central monitoring stack is available.

The [Trust experiment archive](../experiments/trust/README.md) preserves the
discovery notes, acceptance checks and tool rehearsal results.
