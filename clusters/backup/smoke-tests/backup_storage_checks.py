"""Check Backup's system storage and encrypted data mirror."""

import subprocess

from upgrade import Talos

import backup_localpv as localpv
import backup_talos_install as install
from homelab.smoke import SmokeCase
from homelab.talos import bootstrap, config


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

    def test_backup_data_mirror_online_and_unlocked(self) -> None:
        try:
            self.session.check_node_identity(install.NODE_UUID)
            install.verify_data_pool(self.session.command, self.session.fd, "status")
        except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
            self.fail(f"Could not verify the Backup data mirror ({exc})")

    def test_zfs_localpv_ready_with_retained_storage(self) -> None:
        try:
            self.session.check_node_identity(install.NODE_UUID)
            kubectl = bootstrap.executable(install.SCOPE / "bin/kubectl", "kubectl")
            kubeconfig = config.kubernetes_client(self.session.command, self.session.fd)
            with config.memory_file(kubeconfig) as fd:
                localpv.check_driver(localpv.Kubectl(kubectl, fd))
        except (
            KeyError,
            OSError,
            ValueError,
            RuntimeError,
            subprocess.SubprocessError,
        ) as exc:
            self.fail(f"Could not verify Backup LocalPV ({exc})")

    def encrypted_volume_ready(self, name: str) -> None:
        try:
            ready = self.session.encrypted_volume_ready(name)
        except ValueError:
            self.fail(f"{name} must use LUKS2")
        self.assertTrue(ready, f"{name} must be ready with LUKS2")
