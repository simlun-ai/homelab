"""Upgrade paths use public fixtures and never contact Talos in helper tests."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clusters/common"))
import pi_efi
import upgrade

from homelab.talos import maintenance

SCHEMATIC = "1" * 64
INSTALLER = "factory.talos.dev/metal-installer/public-fixture"
EFI_IMAGE = f"docker.io/library/python:public-fixture@sha256:{'3' * 64}"
EFI_PARTITION = "c31ee717-413a-438c-8f8e-98bea657cbdd"
RUNNING = "talos-v1.14.5~1.efi"
TARGET = "Talos-v1.14.6.efi"


class TalosUpgradeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.node = upgrade.Node(
            "10.10.0.10",
            "00d03115-0000-0000-1000-000089261f6e",
            Path("schematic.yaml"),
            "controlplane",
            ("zfs",),
        )
        self.talos = MagicMock(spec=upgrade.Talos)
        self.talos.version.side_effect = ["v1.14.5", "v1.14.6"]
        self.talos.schematic_id.return_value = SCHEMATIC

    def test_upgrade_uses_the_registered_client_and_enrolled_node(self) -> None:
        for cluster in ("trust", "backup"):
            scope = upgrade.ROOT / "clusters" / cluster
            with (
                self.subTest(cluster=cluster),
                TemporaryDirectory(dir="/dev/shm") as ram,
                patch.object(
                    sys,
                    "argv",
                    [
                        "upgrade",
                        "--scope",
                        str(scope),
                        "--ram-root",
                        ram,
                        "--version",
                        "v1.14.8",
                    ],
                ),
                patch.object(upgrade.bootstrap, "harden"),
                patch.object(upgrade.signal, "signal"),
                patch.object(upgrade.bootstrap, "executable", return_value="/talosctl"),
                patch.object(
                    upgrade.cluster_clients, "get_talos_client", return_value=b"client"
                ) as acquire,
                patch.object(upgrade, "upgrade", return_value=INSTALLER) as perform,
                patch.object(
                    upgrade.install_release,
                    "write",
                    return_value=scope / "talos/release.json",
                ),
            ):
                self.assertEqual(upgrade.main(), 0)
                acquire.assert_called_once_with(cluster, Path(ram))
                node = perform.call_args.args[1]
                self.assertEqual(node, upgrade.profile(scope)[0])
                self.assertEqual(perform.call_args.args[2].command[-1], node.address)

    def test_preflight_checks_the_installed_system_mirror(self) -> None:
        talos = upgrade.Talos([], -1)
        with (
            patch.object(
                upgrade.Talos,
                "spec",
                side_effect=[{"uuid": self.node.uuid}, {"diskID": "md127"}],
            ) as spec,
            patch.object(
                upgrade.Talos,
                "read",
                side_effect=[b"raid1\n", b"2\n", b"0\n", b"idle\n"],
            ) as read,
            patch.object(upgrade.Talos, "encrypted_volumes_ready", return_value=True),
        ):
            talos.check_node(self.node)
        spec.assert_called_with("SystemDisks.block.talos.dev", "system-disk")
        self.assertEqual(
            [call.args for call in read.call_args_list],
            [
                ("read", "/sys/class/block/md127/md/level"),
                ("read", "/sys/class/block/md127/md/raid_disks"),
                ("read", "/sys/class/block/md127/md/degraded"),
                ("read", "/sys/class/block/md127/md/sync_action"),
            ],
        )

    def test_preflight_rejects_a_degraded_system_mirror(self) -> None:
        talos = upgrade.Talos([], -1)
        with (
            patch.object(
                upgrade.Talos,
                "spec",
                side_effect=[{"uuid": self.node.uuid}, {"diskID": "md127"}],
            ),
            patch.object(
                upgrade.Talos, "read", side_effect=[b"raid1\n", b"2\n", b"1\n"]
            ),
            self.assertRaisesRegex(ValueError, "md127.*degraded must be 0"),
        ):
            talos.check_node(self.node)

    def test_arm64_updates_verified_efi_before_reboot_and_checks_selected_entry(
        self,
    ) -> None:
        self.talos.efi.side_effect = [
            "systemd-boot 261.2-talos",
            RUNNING,
            EFI_PARTITION,
            "",
            "",
            "menu-hidden",
            TARGET,
            TARGET.lower(),
        ]
        self.talos.read.return_value = b"previous boot"
        operations = MagicMock()
        operations.attach_mock(self.talos.run, "talos")
        with (
            patch.object(
                upgrade.schematic, "resolve_installer_image", return_value=INSTALLER
            ) as image,
            patch.object(upgrade, "debug_efi", operations.efi),
            patch.object(upgrade, "ensure_trust_kms", operations.kms),
            patch.object(upgrade, "wait_for_boot"),
        ):
            upgrade.upgrade(
                Path("trust"),
                self.node,
                self.talos,
                "v1.14.6",
                SCHEMATIC,
                rolling=False,
                efi_image=EFI_IMAGE,
            )
        image.assert_called_once_with(SCHEMATIC, arch="arm64", release="v1.14.6")
        self.assertEqual(
            [call[0] for call in operations.mock_calls],
            ["efi", "talos", "kms", "efi", "talos"],
        )
        self.assertEqual(
            operations.efi.call_args_list,
            [
                call(self.talos, EFI_IMAGE, EFI_PARTITION, RUNNING),
                call(self.talos, EFI_IMAGE, EFI_PARTITION, RUNNING, TARGET),
            ],
        )
        self.talos.run.assert_called_with("reboot", "--mode=powercycle", "--wait=false")
        self.talos.efi.assert_called_with("LoaderEntrySelected")
        self.talos.check_extensions.assert_called_once_with(("zfs",))

    def test_requires_reported_extensions(self) -> None:
        talos = upgrade.Talos([], -1)
        with patch.object(
            upgrade.Talos, "read", return_value=b"spec: {metadata: {name: zfs}}"
        ):
            talos.check_extensions(("zfs",))
            with self.assertRaisesRegex(ValueError, "Missing Talos extensions: other"):
                talos.check_extensions(("zfs", "other"))

    def test_failed_efi_write_never_reboots(self) -> None:
        self.talos.efi.side_effect = [
            "systemd-boot 261.2-talos",
            RUNNING,
            EFI_PARTITION,
            "",
            "",
            "menu-hidden",
            TARGET,
        ]
        with (
            patch.object(
                upgrade.schematic, "resolve_installer_image", return_value=INSTALLER
            ),
            patch.object(
                upgrade, "debug_efi", side_effect=[None, OSError("EFI write failed")]
            ),
            patch.object(upgrade, "ensure_trust_kms"),
            self.assertRaisesRegex(OSError, "EFI write failed"),
        ):
            upgrade.upgrade(
                Path("trust"),
                self.node,
                self.talos,
                "v1.14.6",
                SCHEMATIC,
                rolling=False,
                efi_image=EFI_IMAGE,
            )
        self.talos.run.assert_called_once_with(
            "upgrade",
            "--image",
            INSTALLER,
            "--no-reboot",
            "--timeout=20m",
            timeout=1230,
        )

    def test_pc_uses_native_upgrade_and_still_rejects_wrong_boot(self) -> None:
        self.talos.version.side_effect = ["v1.14.5", "v1.14.5"]
        with (
            patch.object(
                upgrade.schematic, "resolve_installer_image", return_value=INSTALLER
            ) as image,
            patch.object(upgrade, "wait_for_boot"),
            self.assertRaisesRegex(ValueError, "unexpected version or schematic"),
        ):
            upgrade.upgrade(
                Path("backup"),
                self.node,
                self.talos,
                "v1.14.6",
                SCHEMATIC,
                rolling=False,
                efi_image=None,
            )
        image.assert_called_once_with(SCHEMATIC, arch="amd64", release="v1.14.6")
        self.talos.run.assert_called_once_with(
            "upgrade",
            "--image",
            INSTALLER,
            "--reboot-mode=powercycle",
            "--timeout=20m",
            "--drain=false",
            timeout=1230,
        )
        self.talos.efi.assert_not_called()

    def test_pc_upgrades_to_a_new_schematic_at_the_running_version(self) -> None:
        self.talos.version.side_effect = ["v1.14.5", "v1.14.5"]
        self.talos.schematic_id.side_effect = ["2" * 64, SCHEMATIC]
        self.talos.read.return_value = b"previous boot"
        with (
            patch.object(
                upgrade.schematic, "resolve_installer_image", return_value=INSTALLER
            ) as resolve,
            patch.object(upgrade, "wait_for_boot"),
        ):
            result = upgrade.upgrade(
                Path("backup"),
                self.node,
                self.talos,
                "v1.14.5",
                SCHEMATIC,
                rolling=False,
                efi_image=None,
            )
        self.assertEqual(result, INSTALLER)
        resolve.assert_called_once_with(SCHEMATIC, arch="amd64", release="v1.14.5")
        self.talos.check_extensions.assert_called_once_with(("zfs",))

    def test_disk_preference_preserves_other_settings_and_is_idempotent(self) -> None:
        original = "# systemd-boot configuration\n\ntimeout 10\npreferred old.efi\n"
        result = pi_efi.disk_preference(original, TARGET)
        self.assertEqual(
            result,
            "# systemd-boot configuration\n\ntimeout 10\npreferred talos-v1.14.6.efi\n",
        )
        self.assertEqual(pi_efi.disk_preference(result, TARGET), result)


class MaintenanceImageTests(unittest.TestCase):
    def test_python_image_requires_a_digest_in_the_scope_version_file(self) -> None:
        with TemporaryDirectory() as directory:
            scope = Path(directory)
            for image in (EFI_IMAGE, "docker.io/library/python:latest"):
                (scope / "versions.yaml").write_text(
                    f"maintenance_python:\n  image: {image}\n"
                )
                if image == EFI_IMAGE:
                    self.assertEqual(maintenance.python_image(scope), EFI_IMAGE)
                else:
                    with self.assertRaisesRegex(ValueError, "digest-pinned"):
                        maintenance.python_image(scope)


class InstallReleaseTests(unittest.TestCase):
    def test_recorded_version_and_digest_are_the_reinstall_inputs(self) -> None:
        with TemporaryDirectory() as directory:
            scope = Path(directory)
            (scope / "talos").mkdir()
            schematic = scope / "talos/test.schematic.yaml"
            schematic.with_suffix(".id").write_text(SCHEMATIC + "\n")
            image = f"factory.talos.dev/metal-installer/{SCHEMATIC}@sha256:{'2' * 64}"
            for version in ("v1.14.5", "v1.14.6"):
                path = upgrade.install_release.write(scope, version, {SCHEMATIC: image})
                self.assertEqual(path, scope / "talos/release.json")
                self.assertEqual(
                    upgrade.install_release.read(scope, schematic), (version, image)
                )
                self.assertEqual(upgrade.install_release.read(scope), (version, image))
                self.assertEqual(
                    upgrade.install_release.installer_schematic(image), SCHEMATIC
                )
            schematic.with_suffix(".id").write_text("3" * 64 + "\n")
            with self.assertRaisesRegex(
                ValueError, "No digest-pinned reinstall installer"
            ):
                upgrade.install_release.read(scope, schematic)
