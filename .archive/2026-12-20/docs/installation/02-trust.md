# Trust Pi installation and recovery results

Archived on 2026-12-20 from the [runbook at `61945dc`](https://github.com/simlun-ai/homelab/blob/61945dcb4d0cf4bff077429244a51d2a08181763/docs/installation/02-trust.md).
These excerpts cover the original hardware, firmware and installation checks.

## Installation checkpoints

- Encrypted boot from both OS mirror members, locked and same-boot KMS
  recovery, and single-member boot were verified. Kubernetes and workload
  networking were verified.
- [Trust infrastructure](../../../../docs/installation/02-trust.md#deploy-trust-infrastructure) includes ZFS LocalPV,
  [cert-manager](../../../../docs/installation/trust-cert-manager.md), [MetalLB](../../../../docs/installation/trust-metallb.md) and
  [Metrics Server](../../../../docs/installation/trust-headlamp.md#cpu-and-memory-metrics).
- [Trust workloads](../../../../docs/installation/trust-openbao.md) include [OpenBao](../../../../docs/installation/trust-openbao-network.md),
  [External Secrets](../../../../docs/installation/trust-workload-secrets.md),
  [Zot](../../../../docs/installation/trust-zot.md), [the Backup KMS adapter](../../../../docs/installation/trust-talos-kms.md), and
  [Headlamp](../../../../docs/installation/trust-headlamp.md). Headlamp node metrics were verified on
  2026-11-28. The [staging certificate publication check](../../../../docs/installation/trust-cert-manager.md#cross-cluster-certificate-delivery)
  advanced the OpenBao KV entry after reissuance. On 2026-12-13 Trust
  [published the production Garage certificate](../../../../docs/installation/trust-cert-manager.md#first-production-publication)
  to OpenBao and passed all 24 smoke checks.
- The manual R2 backup and isolated Raft restore passed on 2026-11-22.
  The [clean reinstall](../../../../docs/installation/02-trust.md#clean-reinstall-and-openbao-recovery) restored
  production OpenBao from a scheduled backup on 2026-12-08. Both CronJobs
  were re-enabled. A one-off backup and isolated restore
  passed on 2026-12-11 after the job tools volume limit was raised, completing
  the Trust recovery exercise.
- [Backup's first encrypted cold boot](../../../../docs/installation/03-backup.md#first-encrypted-boot)
  successfully used Trust's KMS adapter. The
  [post-recovery KMS check](../../../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
  verified unlock of both Backup system volumes on 2026-12-11.
  Backup verified delivery of the [Garage certificate](../../../../docs/installation/03-backup.md#verify-both-https-certificates)
  and [both server secrets](../../../../docs/installation/03-backup.md#provision-garage-server-secrets).
  [Internal S3 persistence](../../../../docs/installation/03-backup.md#garage-deployment-and-persistence-results)
  and [signed transfers over HTTPS](../../../../docs/installation/03-backup.md#garage-https-results) passed.
  Trust also [published the Backup Headlamp certificate](../../../../docs/installation/03-backup.md#publisher-and-reader-verification)
  on 2026-12-19.
  The Pi and Metal adapter rollouts remain pending.

## Admin session

**Verified 2026-12-16.** Both native commands reached `trust-cp1` in
Zsh and 25/25 smoke checks passed. The Trust session remained usable
after the concurrent Backup session closed.

## Admin certificate lifetime

**Verified on 2026-12-16.** Trust first issued one-hour Kubernetes admin
certificates, then switched to eight hours. Both previews showed only
`cluster.adminKubeconfig.certLifetime`. After each no-reboot apply,
the live configuration matched the repository and all 25 smoke checks
passed. The latest run verified eight hours on a freshly issued certificate.

## UEFI firmware release

The checksum comes from the [release asset metadata](https://api.github.com/repos/pftf/RPi4/releases/tags/v1.53) rechecked on 2026-11-08; proceed only if verification succeeds.

## Original installer boot

1. With the firmware card inserted and USB storage disconnected, power on
   with HDMI and keyboard attached. Press **Esc** at the Raspberry Pi logo
   to enter UEFI setup. Use ACPI and disable **Limit RAM to 3 GB** under
   **Device Manager → Raspberry Pi Configuration → Advanced Configuration**.
   Save and verify after a cold boot. This Trust Pi previously reported
   memory TOTAL `7748` with working Ethernet and all four SSDs detected.
2. Select the whole installer USB disk and unmount its partitions. The target
   uses the [early-network schematic](../../../../clusters/trust/talos/trust-cp1-early-network.schematic.yaml),
   the Talos release in [versions.yaml](../../../../clusters/trust/versions.yaml),
   and the committed ISO SHA-256.

   ```sh
   make -C clusters/trust iso-write DEVICE=/dev/sda
   ```

   Replace `/dev/sda` with the selected USB disk. The target downloads or
   verifies `clusters/trust/boot/metal-arm64.iso`, clears existing disk
   signatures and overwrites the USB using `sudo`. Expect
   `ISO write and read-back verified`. Use `make -C clusters/trust iso` for
   download and checksum verification alone. The install
   target combines the [RAID1 disk selection](../../../../clusters/trust/talos/patches/nodes/trust-cp1/os-mirror.yaml)
   with the ZFS-enabled installer pinned in [`talos/release.json`](../../../../clusters/trust/talos/release.json).
3. Connect only the assigned OS SSDs and the installer. Select the USB ISO
   in UEFI Boot Manager. The console should show maintenance mode at
   `10.10.0.10`. The generic discovery ISO used during the original
   experiment booted with DHCP. The custom installer carries the early
   network arguments required for KMS.

## OS mirror replacement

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

## EFI selection and upgrade

A controlled v1.14.5 reinstall showed that the installer updated the EFI
default and timeout in the running OS, then the Pi restored both previous
values across a firmware reboot.

On 2026-11-29, the [Pi upgrade flow](../../../../runbooks/talos-upgrade.md#raspberry-pi-firmware)
at [`62e094c`](https://github.com/simlun-ai/homelab/commit/62e094c6371a1dee085569f91f5a100105e32fb7)
upgraded `trust-cp1` from Talos v1.14.5 to v1.14.6. The helper wrote
and read back the preference on the mirrored EFI partition. The Pi selected
`Talos-v1.14.6.efi` after a power-cycle reboot without keyboard input.
Post-boot checks verified the expected schematic, the healthy two-member OS
mirror, both LUKS2 system volumes, and the ZFS extension. OpenBao was
unsealed after boot and the coordinator KMS window was locked.
The verified version and installer digest were recorded in
[`talos/release.json`](../../../../clusters/trust/talos/release.json).

## Original pool creation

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

## Production restore

On 2026-12-08 the operator restored production from a scheduled R2 snapshot
and verified unseal, restored workload data, a Zot image pull, Backup
Transit v1 and the KMS endpoint. A [Backup cold boot](../../../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
confirmed both encrypted volumes unlocked through the recovered adapter.
