"""Check the enrolled Backup node and its running Talos release."""

from backup_session import BackupSession
from upgrade import profile, schematic

import backup_talos_install as install
from homelab.smoke import SmokeCase


class BackupTalosNode(SmokeCase[BackupSession]):
    def test_authenticated_node_matches_enrolled_hardware(self) -> None:
        try:
            self.session.check_node_identity(install.NODE_UUID)
        except ValueError:
            self.fail("The responding Talos node does not match Backup's enrolled UUID")

    def test_running_talos_version_matches_install_record(self) -> None:
        expected, _ = install.install_release.read(install.SCOPE)
        self.assertTrue(
            self.session.version() == expected,
            f"Expected Talos {expected} from the Backup install record",
        )

    def test_running_schematic_matches_install_record(self) -> None:
        _, image = install.install_release.read(install.SCOPE)
        expected = install.install_release.installer_schematic(image)
        self.assertTrue(
            self.session.schematic_id() == expected,
            "The running Talos schematic differs from Backup's pinned schematic",
        )
        (node,) = profile(install.SCOPE)
        if schematic.read_id(node.schematic) == expected:
            try:
                self.session.check_extensions(node.required_extensions)
            except ValueError as exc:
                self.fail(str(exc))

    def test_zfs_kernel_module_is_live(self) -> None:
        self.assertEqual(
            self.session.read("read", "/sys/module/zfs/initstate").strip(),
            b"live",
            "The ZFS kernel module must be live",
        )
