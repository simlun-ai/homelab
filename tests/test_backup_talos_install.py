"""Check that node discovery protects Backup's install and bootstrap targets."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

import backup_talos_install as install
import backup_zfs_host as host

MACHINE = b"""version: v1alpha1
---
kind: RAIDArrayConfig
provisioning:
  volumeSelector:
    match: >-
      "/dev/disk/by-id/first" in disk.symlinks ||
      "/dev/disk/by-id/second" in disk.symlinks
"""
DISK_FIRST = b"spec: {dev_path: /dev/sda, symlinks: [/dev/disk/by-id/first]}"
DISK_SECOND = b"spec: {dev_path: /dev/sdb, symlinks: [/dev/disk/by-id/second]}"
UUID = "11111111-1111-4111-8111-111111111111"
SYSTEM_INFO = f"spec: {{uuid: {UUID}}}".encode()


def data_disk_report(second_size: int = install.DATA_DISK_BYTES) -> bytes:
    return yaml.safe_dump_all(
        [
            {
                "metadata": {"id": name},
                "spec": {
                    "dev_path": f"/dev/{name}",
                    "size": size,
                    "transport": "usb",
                    "symlinks": [link],
                },
            }
            for name, link, size in zip(
                ("sdb", "sdc"),
                install.DATA_DISK_LINKS,
                (install.DATA_DISK_BYTES, second_size),
                strict=True,
            )
        ]
    ).encode()


def blank_volumes() -> bytes:
    return yaml.safe_dump_all(
        [
            {
                "metadata": {"id": name},
                "spec": {
                    "type": "disk",
                    "dev_path": f"/dev/{name}",
                    "size": install.DATA_DISK_BYTES,
                    "name": "",
                },
            }
            for name in ("sdb", "sdc")
        ]
    ).encode()


class BackupPoolCreationTests(unittest.TestCase):
    def test_create_requires_fresh_blank_disk_discovery(self) -> None:
        for report in (
            blank_volumes().replace(b"name: ''", b"name: gpt", 1),
            blank_volumes() + b"---\nmetadata: {id: sdc1}\nspec: {parent: sdc}\n",
            b"[]\n",
        ):
            with (
                self.subTest(report=report),
                patch.object(
                    install,
                    "authenticated_resource",
                    side_effect=[data_disk_report(), report],
                ),
                patch.object(install, "verify_data_pool") as operation,
            ):
                with self.assertRaises((ValueError, KeyError)):
                    install.create_data_pool(["/talosctl"], 7)
                operation.assert_not_called()

    def test_create_passes_the_two_verified_disk_mappings(self) -> None:
        with (
            patch.object(
                install,
                "authenticated_resource",
                side_effect=[data_disk_report(), blank_volumes()],
            ),
            patch.object(install, "verify_data_pool") as operation,
        ):
            install.create_data_pool(["/talosctl"], 7)
        first, second = install.DATA_DISK_LINKS
        operation.assert_called_once_with(
            ["/talosctl"],
            7,
            "create",
            str(install.DATA_DISK_BYTES),
            first,
            "sdb",
            second,
            "sdc",
        )

    def test_host_create_uses_stable_links_and_encryption_without_force(self) -> None:
        first, second = install.DATA_DISK_LINKS
        size = install.DATA_DISK_BYTES
        with (
            patch.object(
                sys, "argv", ["host", "create", str(size), first, "sdb", second, "sdc"]
            ),
            patch.object(host, "check_disk") as check,
            patch.object(host.subprocess, "run") as run,
        ):
            host.create_pool()
        self.assertEqual(
            [call.args for call in check.call_args_list],
            [(first, "sdb", size), (second, "sdc", size)],
        )
        run.assert_called_once_with(
            [
                "/usr/sbin/chroot",
                "/host",
                "/usr/local/sbin/zpool",
                "create",
                "-o",
                "ashift=12",
                "-m",
                "none",
                "-O",
                "encryption=aes-256-gcm",
                "-O",
                "keyformat=raw",
                "-O",
                "keylocation=file:///var/lib/backup-zfs/keys/data.key",
                "backup-data",
                "mirror",
                first,
                second,
            ],
            check=True,
        )


class BackupInstallTargetTests(unittest.TestCase):
    def test_requires_two_separately_discovered_members(self) -> None:
        both = DISK_FIRST + b"\n---\n" + DISK_SECOND
        same = both.replace(b"/dev/sdb", b"/dev/sda")
        for disks, valid in ((both, True), (DISK_FIRST, False), (same, False)):
            with (
                self.subTest(valid=valid, disks=disks),
                patch.object(install, "NODE_UUID", UUID),
                patch.object(
                    install, "maintenance_query", side_effect=[SYSTEM_INFO, disks]
                ),
            ):
                if valid:
                    install.check_install_target("/talosctl", MACHINE)
                else:
                    with self.assertRaisesRegex(ValueError, "OS disks"):
                        install.check_install_target("/talosctl", MACHINE)

    def test_rejects_unregistered_uuid_before_disk_query(self) -> None:
        with patch.object(
            install, "maintenance_query", return_value=b"spec: {uuid: different}"
        ) as query:
            with self.assertRaisesRegex(ValueError, "verified Backup UUID"):
                install.check_install_target("/talosctl", MACHINE)
        query.assert_called_once_with("/talosctl", "systeminformation")

    def test_bootstrap_and_reboot_reject_a_different_authenticated_node(self) -> None:
        with (
            patch.object(install, "issue_client", return_value=b"test-client"),
            patch.object(install.bootstrap, "capture_bundle", return_value=SYSTEM_INFO),
            patch.object(install.subprocess, "run") as run,
        ):
            for action in ("bootstrap", "reboot"):
                with (
                    self.subTest(action=action),
                    self.assertRaisesRegex(ValueError, "verified Backup UUID"),
                ):
                    install.run_cluster_action(
                        "/talosctl", b"test-identity", Path("/dev/shm"), action
                    )
        run.assert_not_called()

    def test_bootstrap_targets_only_the_enrolled_node(self) -> None:
        with (
            patch.object(install, "NODE_UUID", UUID),
            patch.object(install, "issue_client", return_value=b"test-client"),
            patch.object(install.bootstrap, "capture_bundle", return_value=SYSTEM_INFO),
            patch.object(install.subprocess, "run") as run,
        ):
            install.run_cluster_action(
                "/talosctl", b"test-identity", Path("/dev/shm"), "bootstrap"
            )
        args = run.call_args.args[0]
        self.assertEqual(
            args[-5:],
            ["--nodes", install.NODE, "--endpoints", install.NODE, "bootstrap"],
        )

    def test_reboot_waits_for_a_fresh_boot_of_the_enrolled_node(self) -> None:
        with (
            patch.object(install, "NODE_UUID", UUID),
            patch.object(install, "issue_client", return_value=b"test-client"),
            patch.object(install.bootstrap, "capture_bundle", return_value=SYSTEM_INFO),
            patch.object(install.subprocess, "run") as run,
        ):
            install.run_cluster_action(
                "/talosctl", b"test-identity", Path("/dev/shm"), "reboot"
            )
        args = run.call_args.args[0]
        self.assertEqual(
            args[-8:],
            [
                "--nodes",
                install.NODE,
                "--endpoints",
                install.NODE,
                "reboot",
                "--mode=powercycle",
                "--wait",
                "--timeout=20m",
            ],
        )
        self.assertTrue(run.call_args.kwargs["check"])

    def test_wipes_only_assigned_partitions_and_disks_in_order(self) -> None:
        partition_report = b"""metadata: {id: sdb}
spec: {type: disk, devicePath: /dev/sdb}
---
metadata: {id: sdc1}
spec: {type: partition, parent: sdc, partitionNumber: 1}
---
metadata: {id: sdb9}
spec: {type: partition, parent: sdb, partitionNumber: 9}
---
metadata: {id: sdd1}
spec: {type: partition, parent: sdd, partitionNumber: 1}
"""
        with (
            patch.object(
                install,
                "authenticated_resource",
                side_effect=[
                    b"metadata: {id: loop0}\nspec: {dev_path: /dev/loop0}\n---\n"
                    + data_disk_report(),
                    partition_report,
                ],
            ),
            patch.object(install.subprocess, "run") as run,
        ):
            install.wipe_data_disks(["/talosctl"], 7)
        self.assertEqual(
            [call.args[0] for call in run.call_args_list],
            [
                ["/talosctl", "wipe", "disk", "--method=FAST", "sdc1", "sdb9"],
                ["/talosctl", "wipe", "disk", "--method=FAST", "sdb", "sdc"],
            ],
        )

    def test_wipe_checks_both_disk_capacities_before_writing(self) -> None:
        with (
            patch.object(
                install, "authenticated_resource", return_value=data_disk_report(128)
            ),
            patch.object(install.subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "Unexpected data disk"):
                install.wipe_data_disks(["/talosctl"], 7)
        run.assert_not_called()

    def test_full_config_preview_omits_values_and_uses_native_dry_run(self) -> None:
        live = """version: v1alpha1
machine: {token: old-sensitive-value}
---
apiVersion: v1alpha1
kind: KubeNodeConfig
taints: {node-role.kubernetes.io/control-plane: NoSchedule}
"""
        desired = b"""version: v1alpha1
machine: {token: new-sensitive-value}
---
apiVersion: v1alpha1
kind: KubeNodeConfig
"""
        self.assertEqual(
            install.config_changes(live, desired),
            [
                "Update machine/cluster.machine",
                "Remove node-role.kubernetes.io/control-plane: NoSchedule from KubeNodeConfig",
            ],
        )
        with (
            patch.object(install, "verify_backup_node"),
            patch.object(
                install, "authenticated_resource", return_value=b"spec: {diskID: md127}"
            ),
            patch.object(
                install.bootstrap,
                "capture_bundle",
                return_value=yaml.safe_dump({"spec": live}).encode(),
            ),
            patch.object(install.config, "validate_machine"),
            patch.object(install.config, "reconcile_machine") as apply,
        ):
            install.reconcile_config(["/talosctl"], 7, desired, preview=True)
        apply.assert_called_once_with(["/talosctl"], 7, desired, preview=True)
