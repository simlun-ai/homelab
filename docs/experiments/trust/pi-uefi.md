# Trust Pi 4 UEFI discovery

Historical record from [the Trust bootstrap revision](https://github.com/simlun-ai/homelab/tree/b887aa32e3b9a9da3a60187ad79bcbd6e620a9ed). The commands, paths and open questions below reflect the state at the time of the experiments. Use the [current installation runbook](../../installation/02-trust.md) to operate or rebuild Trust.

## First installation experiment: Pi 4 UEFI

The first method to try is [pftf/RPi4](https://github.com/pftf/RPi4) firmware on a dedicated microSD card, booting a generic Talos ARM64 installer from USB and installing onto the assigned OS disk mirror. This is a candidate installation method, not a settled design or a verified supported combination.

The SD card remains inserted for normal operation and is a boot dependency outside the disk mirror. Keep all disk operations below confined to the firmware card; the [Trust data disks](../../inventory.md#trust) are not installation targets.

This experiment aims to avoid the modified raw-image/META deletion and manual firmware-copy workaround described in [Talos issue #14555](https://github.com/siderolabs/talos/issues/14555#issuecomment-6464577848). Successful UEFI boot reports exist, but do not establish that our ISO installation, RAID1 failover, upgrades, or KMS unlock work.

### Discovery scope and boot artifacts

Begin with all candidate OS/data disks disconnected. Use a dedicated microSD
card for UEFI and a separate disposable USB stick for the Talos ISO. Neither
medium is a selected OS/data disk. Identify each by model, serial and capacity
before writing it; do not infer a device from `/dev/sdX` ordering. Firmware-card
formatting below deliberately erases only the positively identified card.

| Artifact | Selected release | SHA-256 |
| --- | --- | --- |
| `RPi4_UEFI_Firmware_v1.53.zip` | pftf/RPi4 `v1.53` | `ca9973e2a7a546b3df871cfb7382e656829114b6dfa424f40dc67cc90a217d88` |
| `metal-arm64.iso` | Talos `v1.14.5`, from `clusters/trust/versions.yaml` | `1b1d3b3d49d326da941cab967ffb92e927fa11c2893f5e5da8224dff255306cc` |

Release metadata was rechecked on 2026-11-08. This pins the generic ARM64 ISO,
without a Raspberry Pi overlay, custom schematic or machine configuration.
Keep the ISO hash synchronized with a deliberate Talos pin change. This is an
experiment, not evidence of Raspberry Pi compatibility or a supported mirror
installation method.

The [Talos ISO guide](https://docs.siderolabs.com/talos/v1.14/platform-specific-installations/bare-metal-platforms/iso)
states that applying machine configuration initiates installation, and that an
existing Talos installation on an attached disk can be used when booting an ISO.
Do not apply configuration during discovery. Before later attaching candidate
disks, inventory existing partition/filesystem signatures read-only on the
workstation; an existing Talos system must be reviewed before allowing the Pi
to boot with it attached. Do not erase it merely to obtain maintenance mode.
See the [mirror assignments](../../inventory.md#mirror-assignments) for the selected OS and data disks.

First gate: reach UEFI setup with disks disconnected. Second gate: prepare the
separate ISO USB medium, then boot it into maintenance mode with candidate disks
still disconnected. Later discovery will record UUID stability across cold boots,
Ethernet/MAC, networking/DNS/time and disk/adapter identities in inventory.md.
A live network check does not prove pre-STATE networking or KMS unlock readiness.
No production identity creation, apply, formatting of OS/data disks or cluster
bootstrap belongs to these discovery gates.

### Prepare SD-first EEPROM boot

The Pi EEPROM bootloader must select SD before USB so that EDK2 runs before the disk bootloader. EEPROM boot order and EDK2's subsequent OS boot order are separate settings.

If SD-first boot is already configured, skip this step. Otherwise, on the workstation, use Raspberry Pi Imager with a spare card:

1. Select Raspberry Pi 4, then **Misc utility images → Bootloader → SD Card Boot**.
2. Write the recovery card.
3. Power off the Pi, disconnect USB disks, insert the recovery card, and power on.
4. Wait for a green HDMI screen and a steadily flashing activity LED.
5. Power off and remove the card.

This resets the EEPROM bootloader configuration. The recovery card may then be reformatted for UEFI below. See the [Raspberry Pi bootloader recovery instructions](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#reflash-the-bootloader).

### Download firmware on the Linux workstation

Use the release ZIP, not GitHub's source archive. Version 1.53 remains the
experiment pin. From the repository root, create an ignored working directory;
run the remaining download/card-preparation blocks from that directory:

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

### Download the Talos discovery ISO

From the same `clusters/trust/boot` directory, read the central Talos pin without
probing an installed CLI, then download the generic ARM64 ISO:

```bash
talos_release=$(python3 -I -B -c 'import runpy; print(runpy.run_path("../tooling.py")["version"](../../installation/"talos"))')
curl -fL -o metal-arm64.iso \
  "https://github.com/siderolabs/talos/releases/download/${talos_release}/metal-arm64.iso"

echo '1b1d3b3d49d326da941cab967ffb92e927fa11c2893f5e5da8224dff255306cc  metal-arm64.iso' \
  | sha256sum --check
```

The hash is from the [Talos release asset metadata](https://api.github.com/repos/siderolabs/talos/releases/tags/v1.14.5).
Stop on any error. These commands download files only; writing the ISO to a
separate USB stick is a later step after that device is positively identified.
The ZIP must be extracted onto the FAT firmware card; it must not be flashed
as an image. The ISO uses a separate installer medium.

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

### First UEFI boot

1. With power off, leave USB storage disconnected and connect HDMI and a USB keyboard.
2. Insert the firmware card and power on.
3. Press **Esc** at the Raspberry Pi logo to enter UEFI setup. With no OS attached, a boot menu or shell is expected.
4. Under **Device Manager → Raspberry Pi Configuration → Advanced Configuration** (wording may vary), retain ACPI and initially retain the default 3 GB RAM limit.
5. If the defaults are unchanged, no settings need saving. Power off fully, power on, and press **Esc** to confirm UEFI setup opens again. If making a deliberate change, save it and verify that setting separately after a cold boot.

After the first successful Talos boot, disable **Limit RAM to 3 GB**, reboot, and verify full memory availability plus working Ethernet and USB storage. The default limit addresses Pi DMA constraints; see [pftf's compatibility notes](https://github.com/pftf/RPi4#initial-notice).

The firmware card is ready once UEFI setup works. Keep it inserted. The next
experiment is to write the checksum-verified generic ARM64 ISO to the separately
identified USB installer and boot with candidate disks disconnected. Exact USB
device selection/write commands will be confirmed at that gate. RAID selectors
and installation commands remain TODO. After a future installation, prefer disk
boot entries over network boot entries in EDK2.

Artifact preparation (2026-11-08): both pinned downloads were retrieved and
SHA-256 verified in the development workspace; firmware ZIP inspection confirmed
`RPI_EFI.fd`, `config.txt`, `start4.elf` and `fixup4.dat` at its root. The central
Talos-pin lookup command was also checked. No card was written or Pi booted by
these checks. The operator subsequently completed EEPROM/card preparation and
reached UEFI setup as recorded below.

### Experiment record and acceptance checks

Record the repository revision, EEPROM and EDK2 versions/settings, Talos image/schematic, assigned disk identities, results, and remaining issues here. Do not mark these complete until tried.

- [x] Operator completed SD-first EEPROM configuration (2026-11-08).
- [x] Prepared firmware card reaches UEFI setup (2026-11-08).
- [x] UEFI Firmware v1.53 confirmed; setup reached again after a full power cycle, with no settings changes (2026-11-09).
- [x] UEFI RAM-cap disable remained effective after a full cold boot (2026-11-09); other deliberately changed settings need separate verification.
- [x] Generic Talos ARM64 ISO reaches maintenance mode via manual USB selection in UEFI Boot Manager (2026-11-09).
- [ ] Automatic selection of the intended USB installer boot entry is verified, if needed for this experiment.
- [x] Record initial node UUID, running Talos version, Ethernet/MAC/link, limited-memory baseline and synchronized-time status (2026-11-09).
- [x] Repeat UUID, physical interface/MAC, Ethernet link, memory and synchronized-time observations after disabling the RAM cap and cold booting (2026-11-09).
- [x] Validate the corrected Pi LinkConfig and public render offline with pinned Talos tooling (2026-11-09).
- [x] Verify the KMS A record through the UniFi resolver from the operator workstation (2026-11-09).
- [x] Rehearse the Pi's static address, default route, DNS and timed DHCP rollback in maintenance mode (2026-11-09).
- [ ] Verify fresh time sync and KMS connectivity during actual pre-STATE boot. UUID stability across other firmware/reinstall changes remains unverified.

The temporary `TCPProbeConfig` resolved `kms.k8s-aux.simlun.se` to
`10.10.0.5` and timed out connecting to TCP 443. Its failed status accounts
for the dashboard's connectivity warning. Talos reported synchronized
time, with the status last updated before the static configuration took
effect. Pi-side TLS, KMS authentication and encrypted STATE unlock remain pending.
- [x] Inspect candidate SSDs and existing signatures read-only on the workstation (2026-11-09).
- [x] Record the sampled USB-to-SATA adapter model and verify that Talos detects all four SSDs together with matching ATA links (2026-11-09).
- [x] Recheck all four ATA links and capacities after a cold boot (2026-11-09).
- [x] Record the selected OS and data mirror members by ATA link in [inventory.md](../../inventory.md#mirror-assignments).
- [x] Verify that Talos maintenance mode reports both OS candidates as whole disks (2026-11-09).
- [x] Generic Talos ARM64 live environment uses the increased RAM after removing the limit: TOTAL `7748` (2026-11-09).
- [ ] Generic Talos ARM64 live environment sees and operates with the selected disks/adapters.
- [ ] Firmware card does not confuse Talos EFI/system-disk discovery.
- [x] Operator validated the standalone RAID1 draft offline with the pinned client in strict metal mode (2026-11-09).
- [ ] Installation onto MD RAID1 with metadata `1.0` completes without META deletion or copying firmware.
- [x] Installed Talos cold boots with installation media removed (2026-11-15).
- [x] Cold boot succeeds with either OS disk disconnected, tested separately after restoring mirror health between tests (2026-11-16).
- [x] Rehearse replacing one OS SSD (verified 2026-11-17). Boot from the surviving member, verify the replacement's ATA link and size, update only the RAID member selector, then verify a two-member array, completed resync and boot from the replacement. Talos reconciliation adds matches. Removing the old link alone does not remove a member.
- [ ] Talos upgrade and subsequent cold boot work.
- [ ] Independent coordinator KMS unlock works, including a cold startup.

Results (2026-11-08): **First UEFI setup boot passed.** The operator completed
the Raspberry Pi Imager SD Card Boot EEPROM step, then used a different card
(reported as 14.8 GiB at `/dev/sda` on `simlun-x1`) for the documented pftf/RPi4
v1.53 firmware preparation and reported reaching UEFI setup. `/dev/sda` is a
workstation observation, not a persistent card identifier. Card model/exact byte
capacity and EEPROM version have not been captured. The exact BOOT_ORDER
value and individual ACPI/RAM values were not reported.

Follow-up (2026-11-09): the operator read **UEFI Firmware v1.53** from setup,
powered the Pi off fully, then pressed **Esc** at the Pi logo after powering on
and returned to UEFI settings. No UEFI settings had been changed. This verifies
repeatable cold boot into setup, not persistence of modified settings.

Talos live boot (2026-11-09): after preparing the separate USB installer from the
pinned generic ARM64 ISO procedure, the operator manually selected it in UEFI
Boot Manager. Talos reached maintenance mode and displayed DHCP address
`10.10.0.246` on the intended network. This is a temporary discovery address,
not application of the planned static `10.10.0.10` configuration. Automatic USB
selection was not verified by this boot. The read-only baseline below subsequently
captured running version, UUID, interface/MAC, memory and time state. No machine configuration, disk installation or Kubernetes
bootstrap was performed in this step.

### Read-only live baseline (2026-11-09)

The operator queried the maintenance API at DHCP `10.10.0.246` using the scoped
client. The observations describe the live environment, not applied production
configuration or installed/encrypted Talos.

| Observation | Reported value |
| --- | --- |
| Client/server | Talos `v1.14.5`, SHA `dad8d3ed`; client Linux amd64, server Linux arm64 |
| Hardware | Raspberry Pi Foundation, Raspberry Pi 4 Model B; SMBIOS version `D03115` |
| Serial | `1000000089261F6E` |
| Firmware | `UEFI Firmware v1.53` |
| Hardware UUID | `00d03115-0000-0000-1000-000089261f6e` |
| Physical Ethernet | `enabcm6e4ei0`, alternative name `enxd83add37d639`, driver `bcmgenet` |
| Permanent/current Ethernet MAC | `d8:3a:dd:37:d6:39` |
| Link | Up, 1000 Mbit/s, full duplex; MTU 1500 |
| Memory | `talosctl memory`: TOTAL `2848`, AVAILABLE `2483`; initial RAM-limit settings unchanged |
| Time status | `synced: true`, `syncDisabled: false`, `epoch: 1` |

The memory total is consistent with the initial UEFI 3 GB cap; nominal physical
inventory remains 8 GB; the subsequent full-memory result is recorded below. Initial
resource timestamps were `2026-08-31`, while TimeStatus was subsequently updated
at `2026-11-08T23:20:01Z`. This is consistent with a clock correction after boot;
it does not establish when time became usable relative to encrypted STATE/TLS.

**Network configuration:** the public LinkConfig targets the observed physical
link `enabcm6e4ei0`. The static address, DNS resolution and routing still
require live verification before relying on them for KMS unlock.

### Full-memory cold-boot verification (2026-11-09)

The operator disabled the UEFI 3 GB RAM limit, saved the change and cold booted
the same Talos live media. Read-only queries again reached DHCP `10.10.0.246`.

| Check | Result after cold boot |
| --- | --- |
| Firmware | `UEFI Firmware v1.53` |
| UUID | Unchanged: `00d03115-0000-0000-1000-000089261f6e` |
| Ethernet | Same `enabcm6e4ei0`, alternative `enxd83add37d639`, MAC `d8:3a:dd:37:d6:39`, driver `bcmgenet` |
| Link | Up, 1000 Mbit/s, full duplex, MTU 1500 |
| Memory | TOTAL increased from `2848` to `7748`; AVAILABLE `7203` |
| Time | `synced: true`, `syncDisabled: false`, `epoch: 1`; updated `2026-11-08T23:34:44Z` |

The increased RAM is available after the cold boot, confirming the RAM-cap
change remained effective. UUID and physical Ethernet continuity passed for
this observed settings change; this does not establish UUID stability across
firmware upgrades or reinstall. Successful live Ethernet/time checks do not
establish pre-STATE/KMS readiness or disk/adapter compatibility.

### Workstation disk inspection (2026-11-09)

The operator inspected four candidate SATA SSDs individually on `simlun-x1`.
Each appeared as `/dev/sda` with `119.2G` displayed by `lsblk`, and the output
listed no partitions or mountpoints. `wipefs --no-act` reported a DOS/MBR
signature at `0x1fe` on the Intenso and no signatures on the other three.
The [candidate disk inventory](../../inventory.md#candidate-disk-inventory) records
the exact ATA models, serials and workstation device links.

Use the [mirror assignments](../../inventory.md#mirror-assignments) to identify
the intended OS targets. Verify the physical interface and planned address
before applying a machine configuration.

If the firmware card fails, power off and recreate it from the pinned archive; recheck SD-first EEPROM boot. Preserve the previous boot media/settings for rollback. Reverting a Talos disk installation needs its own recovery procedure before destructive installation is attempted.
