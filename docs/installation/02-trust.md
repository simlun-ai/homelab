# 02 - Trust

Trust is a single-node Talos cluster on `k8s-aux` (VLAN 10). The Pi
`trust-cp1` uses `10.10.0.10/24`. Its encrypted system volumes unlock
through the independent coordinator KMS on `ups-aux` (`10.10.0.5`).
See the [hardware inventory](../inventory.md#trust) and the
[coordinator runbook](01-main-coordinator.md).

## Current position

- Encrypted boot from both OS mirror members, locked and same-boot KMS
  recovery, and single-member boot were verified. Kubernetes and workload
  networking were verified.
- [Trust infrastructure](#deploy-trust-infrastructure) includes ZFS LocalPV,
  [cert-manager](trust-cert-manager.md), [MetalLB](trust-metallb.md) and
  [Metrics Server](trust-headlamp.md#cpu-and-memory-metrics).
- [Trust workloads](trust-openbao.md) include [OpenBao](trust-openbao-network.md),
  [External Secrets](trust-workload-secrets.md),
  [Zot](trust-zot.md), [the Backup KMS adapter](trust-talos-kms.md), and
  [Headlamp](trust-headlamp.md). Headlamp node metrics were verified on
  2026-11-28. The [staging certificate publication check](trust-cert-manager.md#cross-cluster-certificate-delivery)
  advanced the OpenBao KV entry after reissuance. On 2026-12-13 Trust
  [published the production Garage certificate](trust-cert-manager.md#first-production-publication)
  to OpenBao and passed all 24 smoke checks.
- The manual R2 backup and isolated Raft restore passed on 2026-11-22.
  The [clean reinstall](#clean-reinstall-and-openbao-recovery) restored
  production OpenBao from a scheduled backup on 2026-12-08. Both CronJobs
  were re-enabled. A one-off backup and isolated restore
  passed on 2026-12-11 after the job tools volume limit was raised, completing
  the Trust recovery exercise.
- [Backup's first encrypted cold boot](03-backup.md#first-encrypted-boot)
  successfully used Trust's KMS adapter. The
  [post-recovery KMS check](03-backup.md#verify-backup-kms-after-trust-recovery)
  verified unlock of both Backup system volumes on 2026-12-11.
  Backup verified delivery of the [Garage certificate](03-backup.md#verify-both-https-certificates)
  and [both server secrets](03-backup.md#provision-garage-server-secrets).
  [Internal S3 persistence](03-backup.md#garage-deployment-and-persistence-results)
  and [signed transfers over HTTPS](03-backup.md#garage-https-results) passed.
  Trust also [published the Backup Headlamp certificate](03-backup.md#publisher-and-reader-verification)
  on 2026-12-19.
  The Pi and Metal adapter rollouts remain pending.

## Open an admin shell

For repeated commands on a running Trust cluster, use the Linux
operator workstation with the wrapped identity checked out. Run these
commands directly in a terminal from the repository root.

```zsh
make python-tools
make -C clusters/trust tools
make -C clusters/trust admin-session
```

Touch the YubiKey once. When the prompt shows `[trust,7h59m]` or a
similar countdown, check the selected node and run the smoke suite.

```sh
kubectl get nodes
talosctl version
make -C clusters/trust smoke-test
```

Expect `trust-cp1` and no further touches for these commands. Use a
separate terminal for another cluster. Type `exit` to remove this session's
credentials. Your shell's normal history settings apply.
See [interactive admin sessions](../security/security.md#interactive-admin-sessions)
for Bash and Zsh selection, expiry and separate authorization.

**Verified 2026-12-16.** Both native commands reached `trust-cp1` in
Zsh and 25/25 smoke checks passed. The Trust session remained usable
after the concurrent Backup session closed.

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
[verify a scheduled backup and restore](trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore).

Each read-only check reports pass or fail. A failure returns a nonzero exit
status. The infrastructure suite checks the [eight-hour Kubernetes admin
certificate policy](../security/security.md#kubernetes-admin-certificates).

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

**Verified on 2026-12-16.** Trust first issued one-hour Kubernetes admin
certificates, then switched to eight hours. Both previews showed only
`cluster.adminKubeconfig.certLifetime`. After each no-reboot apply,
the live configuration matched the repository and all 25 smoke checks
passed. The latest run verified eight hours on a freshly issued certificate.

## Inspect ZFS storage

Run the read-only report from the operator workstation. Outside a Trust
admin session, touch the YubiKey for the Talos identity.

```zsh
make -C clusters/trust zfs-status
```

The report prints each OpenZFS command and its raw output, then summarizes
all imported pools, including health, capacity, and scrub or resilver status.
It also lists filesystems and volumes with their space usage and key status,
and shows the snapshot count and newest snapshot per dataset in UTC.
[OpenZFS pool status](https://openzfs.github.io/openzfs-docs/man/master/8/zpool-status.8.html)
[OpenZFS dataset and snapshot listing](https://openzfs.github.io/openzfs-docs/man/master/8/zfs-list.8.html)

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
make python-tools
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
2. Select the whole installer USB disk and unmount its partitions. The target
   uses the [early-network schematic](../../clusters/trust/talos/trust-cp1-early-network.schematic.yaml),
   the Talos release in [versions.yaml](../../clusters/trust/versions.yaml),
   and the committed ISO SHA-256.

   ```sh
   make -C clusters/trust iso-write DEVICE=/dev/sda
   ```

   Replace `/dev/sda` with the selected USB disk. The target downloads or
   verifies `clusters/trust/boot/metal-arm64.iso`, clears existing disk
   signatures and overwrites the USB using `sudo`. Expect
   `ISO write and read-back verified`. Use `make -C clusters/trust iso` for
   download and checksum verification alone. The install
   target combines the [RAID1 disk selection](../../clusters/trust/talos/patches/nodes/trust-cp1/os-mirror.yaml)
   with the ZFS-enabled installer pinned in [`talos/release.json`](../../clusters/trust/talos/release.json).
3. Connect only the assigned OS SSDs and the installer. Select the USB ISO
   in UEFI Boot Manager. The console should show maintenance mode at
   `10.10.0.10`. The generic discovery ISO used during the original
   experiment booted with DHCP. The custom installer carries the early
   network arguments required for KMS.

### Pi installation preflight

The [OS mirror selector](../../clusters/trust/talos/patches/nodes/trust-cp1/os-mirror.yaml)
selects the Intenso and Silicon Power SSDs by their exact ATA links.
The [install disk selector](../../clusters/trust/talos/patches/nodes/trust-cp1/unattended-install.yaml)
targets `md-name-talos:boot`. Keep the Fanxiang
and Patriot ZFS members disconnected during installation. Repeat read-only
disk discovery after hardware or adapter changes.

Verify the kernel command line, address, time sync and KMS reachability in
maintenance mode. The [early-network schematic](../../clusters/trust/talos/trust-cp1-early-network.schematic.yaml) configures `enabcm6e4ei0` with
`10.10.0.10/24`, gateway and resolver `10.10.0.1`, and the tested early
NTP address `162.159.200.1`. The installed image must also carry those
arguments. For a changed installer, [verify its UKI](#verify-early-networking-in-the-installer).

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
`EPHEMERAL`. For empty etcd, run the bootstrap target once. It recovers the
existing wrapped identity and issues a short-lived Talos client in memory.
If restoring existing Kubernetes state, choose the
etcd recovery procedure before bootstrapping.

```sh
make -C clusters/trust bootstrap
```

Confirm `/readyz`, node readiness, all `kube-system` pods, workload DNS, and
pod-to-pod and ClusterIP networking. The `kubectl` Make target
recovers a Kubernetes client in memory.

```sh
make -C clusters/trust kubectl KUBECTL_ARGS='get nodes -o wide'
make -C clusters/trust kms-window-lock
```

Check that the KMS window has zero remaining time and an empty
authorization list.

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
3. Update the [OS mirror selector](../../clusters/trust/talos/patches/nodes/trust-cp1/os-mirror.yaml)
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
and the [administration policy](../security/security.md#talos-administration-credentials).
The public render omits the secret-bearing machine configuration. Use
`install-config-validate` and `install-config-apply` to assemble it in memory.

## Trust installer schematic and ZFS

The [Trust OS schematic](../../clusters/trust/talos/trust-cp1-zfs.schematic.yaml)
includes the Pi's early network arguments and the `siderolabs/zfs` extension.
The [public node patches](../../clusters/trust/talos/patches/nodes/trust-cp1/zfs-module.yaml)
load the ZFS kernel module. The install targets use the digest-pinned ARM64
image for this schematic from [`talos/release.json`](../../clusters/trust/talos/release.json).

To regenerate the schematic ID from the checked-in YAML, run:

```sh
make -C clusters/trust schematic-id SCHEMATIC=talos/trust-cp1-zfs.schematic.yaml
```

Image Factory returns the ID of its canonical representation. Commit the
generated `trust-cp1-zfs.schematic.id` alongside any schematic change. Use
the [shared Talos upgrade](../../runbooks/talos-upgrade.md) to roll out changes
to the installed image and update the reinstall pin after verification. If the
running node predates the ZFS module patch, [preview and apply the full
configuration](#reconcile-the-running-talos-configuration).

After boot, verify the ZFS extension and `/dev/zfs`. If the pool is already
in service, verify the local key file and pool readiness. If a reset or
reinstall clears `EPHEMERAL`, restore the key from its existing wrapped
record before importing and unlocking the data pool.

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

### Console and boot verification

Open the Trust KMS window before rebooting. With the UEFI microSD and both
OS SSDs attached and the USB installer removed, run from the workstation:

```sh
make -C clusters/trust reboot
```

Outside a Trust admin session, touch the YubiKey for the Talos identity.
The command requests a power-cycle reboot and returns when Talos accepts it.
Watch the console and press **Esc** at the Raspberry Pi logo to enter UEFI
setup. If the request loses its connection, check the console before retrying.

Configure and test the Pi's UEFI boot order with both OS SSDs ahead of PXE.
A controlled v1.14.5 reinstall showed that the installer updated the EFI
default and timeout in the running OS, then the Pi restored both previous
values across a firmware reboot.

On 2026-11-29, the [Pi upgrade flow](../../runbooks/talos-upgrade.md#raspberry-pi-firmware)
at [`62e094c`](https://github.com/simlun-ai/homelab/commit/62e094c6371a1dee085569f91f5a100105e32fb7)
upgraded `trust-cp1` from Talos v1.14.5 to v1.14.6. The helper wrote
and read back the preference on the mirrored EFI partition. The Pi selected
`Talos-v1.14.6.efi` after a power-cycle reboot without keyboard input.
Post-boot checks verified the expected schematic, the healthy two-member OS
mirror, both LUKS2 system volumes, and the ZFS extension. OpenBao was
unsealed after boot and the coordinator KMS window was locked.
The verified version and installer digest were recorded in
[`talos/release.json`](../../clusters/trust/talos/release.json).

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

Outside a Trust admin session, touch the YubiKey for the Talos identity.
Always authorize recovery of the enrolled ZFS key separately.
A temporary receiver pod on `trust-cp1` mounts only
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

Once the infrastructure root is installed, use
[`smoke-test-infrastructure`](#smoke-test-the-running-installation) for routine
checks of the data mirror and its encryption key through the LocalPV plugin.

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
[workstation environment](../../README.md#workstation-python) ready. First import only `trust-data` with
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

  make python <<'PY'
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
pinned maintenance image in Trust's [versions file](../../clusters/trust/versions.yaml) as
`debug_image`. Keep the input stream open through command completion when
calling it from a non-interactive wrapper.

```sh
talosctl --endpoints 10.10.0.10 --nodes 10.10.0.10 debug --namespace cri \
  --args '/usr/sbin/chroot,/host,/usr/local/sbin/zfs,get,-r,compression,trust-data' \
  "$debug_image"
```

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

Use the [production OpenBao restore runbook](../../runbooks/trust-openbao-restore.md)
alongside the [Trust Pi rebuild checklist](#trust-pi-rebuild-checklist).
It covers independent recovery prerequisites, the retained ZFS pool and Zot
claim, a fresh Raft claim, and the order for restoring traffic and schedules.

On 2026-12-08 the operator restored production from a scheduled R2 snapshot
and verified unseal, restored workload data, a Zot image pull, Backup
Transit v1 and the KMS endpoint. A [Backup cold boot](03-backup.md#verify-backup-kms-after-trust-recovery)
confirmed both encrypted volumes unlocked through the recovered adapter.

## Follow-up work

- [ ] Evaluate Talos [RegistryMirrorConfig](https://docs.siderolabs.com/talos/v1.14/configure-your-talos-cluster/images-container-runtime/pull-through-cache),
  including upstream selection, pre-seeding, fallback and Trust bootstrap
  recovery. Decide whether other clusters share Trust's Zot or run their
  own instances.
- [ ] Install [lightweight monitoring collectors](../clusters.md#central-monitoring)
  after Pi's central monitoring stack is available.
