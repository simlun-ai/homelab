"""Check that node discovery protects Backup's install and bootstrap targets."""

import unittest
from pathlib import Path
from unittest.mock import patch

import backup_talos_install as install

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

    def test_bootstrap_rejects_a_different_authenticated_node(self) -> None:
        with (
            patch.object(install, "issue_client", return_value=b"test-client"),
            patch.object(install.bootstrap, "capture_bundle", return_value=SYSTEM_INFO),
            patch.object(install.subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "verified Backup UUID"):
                install.run_cluster_action(
                    "/talosctl", b"test-identity", Path("/dev/shm"), "bootstrap"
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
