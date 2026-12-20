"""Check Backup's system storage and encrypted data mirror."""

import subprocess

from backup_session import BackupSession

import backup_talos_install as install
from homelab.smoke import SmokeCase


class BackupStorage(SmokeCase[BackupSession]):
    def test_os_raid1_mirror_healthy(self) -> None:
        try:
            self.session.check_system_mirror()
        except ValueError as exc:
            self.fail(str(exc))

    def test_state_volume_ready_with_luks2(self) -> None:
        self.encrypted_volume_ready("STATE")

    def test_ephemeral_volume_ready_with_luks2(self) -> None:
        self.encrypted_volume_ready("EPHEMERAL")

    def test_backup_data_mirror_online_and_unlocked(self) -> None:
        try:
            self.session.check_node_identity(install.NODE_UUID)
            install.verify_data_pool(self.session.command, self.session.fd, "status")
        except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
            self.fail(f"Could not verify the Backup data mirror ({exc})")

    def encrypted_volume_ready(self, name: str) -> None:
        try:
            ready = self.session.encrypted_volume_ready(name)
        except ValueError:
            self.fail(f"{name} must use LUKS2")
        self.assertTrue(ready, f"{name} must be ready with LUKS2")
