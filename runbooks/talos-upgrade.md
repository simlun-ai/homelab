# Upgrade Talos

Run from the homelab checkout on the designated Linux workstation during a
maintenance window. Install the [workstation Python tools](../README.md#workstation-python) and the
cluster's pinned client as described in its installation runbook. Review the
release notes and the cluster's backup and recovery prerequisites before
starting. If you use an [admin session](../docs/security/security.md#interactive-admin-sessions),
allow enough time before expiry for the entire upgrade and verification.
Outside a session, touch the YubiKey for the enrolled Talos identity.
Trust KMS authorization remains separate.

```sh
make -C clusters/trust upgrade TALOS_VERSION=v1.14.6
```

Use the same target in the desired scope.

| Scope | Boot flow | Recovery prerequisite |
| --- | --- | --- |
| Trust | ARM64, mirrored Pi EFI | Load the [coordinator SSH key](coordinator-ssh-key.md#load-before-management-operations). The target opens a locked KMS window before reboot or checks that the active window has enough time. |
| Backup | amd64, native Talos upgrade | Keep the [Trust-hosted KMS adapter](talos-kms-adapter.md) and its OpenBao backend available. Backup's current single-node profile skips Kubernetes drain so it can run before Kubernetes bootstrap. |
| Pi | ARM64, mirrored Pi EFI | Enroll the node profile, scoped client and wrapped Talos identity at installation. Verify the cluster's KMS endpoint is available before an upgrade. |
| Metal | amd64, native Talos upgrade | Enroll the node profile, scoped client and wrapped Talos identity at installation. Verify the cluster's KMS endpoint is available before an upgrade. |

The Make target resolves and verifies a digest-only installer from the
cluster's enrolled schematic and the requested release. Each node must match
its registered hardware UUID and report healthy encrypted system volumes
and a healthy, idle two-member RAID1 on the Talos system disk. The flow
supports patch upgrades and adjacent minor releases within the same major
version. It checks the booted release, schematic, volumes, and required
extensions after reboot. A node already running the requested release and
schematic passes the checks without rebooting.

After every enrolled node and the final health check pass, Make updates the
cluster's `talos/release.json` in the working tree. Review and commit that
small diff after each upgrade. The file records the verified release and a
digest-only installer for each schematic, and the install configuration
targets read it for a fresh install or reinstall. It stays at the last
fully verified release during an incomplete rollout. Workstation tools and
maintenance media have separate pins in `versions.yaml` and their checksum
files. Follow the [version synchronization checklist](../AGENTS.md#keep-documentation-synchronized)
when committing the release update.

## Raspberry Pi firmware

The Pi 4 EDK2 firmware [loses OS-written EFI variables across reboot](https://github.com/tianocore/edk2-platforms/blob/master/Platform/RaspberryPi/RPi4/Readme.md#nvram).
Prepare the one-time console baseline with **Menu hidden**, a normal boot
entry, and the preferred EFI override cleared. The flow checks this
baseline and verifies that the running EFI partition is on a healthy
assembled MD mirror before staging. It requires systemd-boot with support
for the `preferred` option in `loader.conf`. The EFI helper uses the
`maintenance_python.image` ARM64 digest pin in the cluster's `versions.yaml`.
Trust uses the same pin for ZFS key delivery.

The installer runs with `--no-reboot`. The helper verifies the new and
running UKI files and writes the new on-disk preference on the mirrored
EFI partition. That preference takes priority over the older EFI default.
The helper reads back the change and unmounts before requesting a
power-cycle reboot. It then checks the selected EFI entry along with the
running release and schematic.

The on-disk handoff passed its first live test on Trust. See the
[Trust boot procedure](trust.md#console-and-boot-verification).

Keep the console available for the first live validation on each Pi.
If recovery is needed, hold **Space** during boot and select the previous
normal Talos entry. If an upgrade stops before reboot, check the failing
stage and correct it before retrying. A staged Pi install temporarily
changes the visible EFI timeout to five seconds. If preparation stopped
after staging, use the console to confirm the next boot choice before
rebooting or retrying. After any reboot error, verify the node and boot
image before reissuing the upgrade. Close the Trust KMS window after
verification.

## Enroll a cluster scope

Register the cluster in the [client registry](../scripts/cluster_clients.py).
Its Talos node must be one of the control planes in the upgrade profile.
An installed cluster supplies checked-in client pins and
`talos/upgrade.yaml` under its own scope. List the provisioned node IPs,
hardware UUIDs, roles (`controlplane` or `worker`), and public schematic
paths relative to `talos/`. Set `required_extensions` for names the running
image must report after boot. Commit each generated schematic ID alongside
its source. Trust and Backup provide [examples](../clusters/trust/talos/upgrade.yaml).

Keep all nodes in the profile. For a multi-node profile, Make checks Talos
cluster health before staging and between nodes, and upgrades control planes
before workers, one node at a time. [Pi](../.worklog/todo/1-planned/prepare-pi-bootstrap.md) and [Metal](../.worklog/todo/3-deferred/prepare-metal-bootstrap.md) require their live
installation data before their upgrade targets can run.
