"""Check the enrolled Backup node and its running Talos release."""

from upgrade import Talos, schematic

import backup_talos_install as install
from homelab.smoke import SmokeCase


class BackupTalosNode(SmokeCase[Talos]):
    def test_authenticated_node_matches_enrolled_hardware(self) -> None:
        try:
            self.session.check_node_identity(install.NODE_UUID)
        except ValueError:
            self.fail("The responding Talos node does not match Backup's enrolled UUID")

    def test_running_talos_version_matches_install_record(self) -> None:
        expected, _ = install.install_release.read(install.SCOPE, install.SCHEMATIC)
        self.assertTrue(
            self.session.version() == expected,
            f"Expected Talos {expected} from the Backup install record",
        )

    def test_running_schematic_matches_install_record(self) -> None:
        expected = schematic.read_id(install.SCHEMATIC)
        self.assertTrue(
            self.session.schematic_id() == expected,
            "The running Talos schematic differs from Backup's pinned schematic",
        )
