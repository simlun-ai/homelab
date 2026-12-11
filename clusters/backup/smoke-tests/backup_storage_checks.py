"""Check Backup's installed system mirror and encrypted volumes."""

from upgrade import Talos

from homelab.smoke import SmokeCase


class BackupStorage(SmokeCase[Talos]):
    def test_os_raid1_mirror_healthy(self) -> None:
        try:
            self.session.check_system_mirror()
        except ValueError as exc:
            self.fail(str(exc))

    def test_state_volume_ready_with_luks2(self) -> None:
        self.encrypted_volume_ready("STATE")

    def test_ephemeral_volume_ready_with_luks2(self) -> None:
        self.encrypted_volume_ready("EPHEMERAL")

    def encrypted_volume_ready(self, name: str) -> None:
        try:
            ready = self.session.encrypted_volume_ready(name)
        except ValueError:
            self.fail(f"{name} must use LUKS2")
        self.assertTrue(ready, f"{name} must be ready with LUKS2")
