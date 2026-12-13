"""Check Backup's system storage and encrypted data mirror."""

import json
import subprocess
from typing import cast

from upgrade import Talos

import backup_talos_install as install
from homelab.smoke import SmokeCase
from homelab.talos import authority, bootstrap, config

DRIVER = "zfs.csi.openebs.io"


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
                self.check_localpv(kubectl, fd)
        except (
            KeyError,
            OSError,
            ValueError,
            RuntimeError,
            subprocess.SubprocessError,
        ) as exc:
            self.fail(f"Could not verify Backup LocalPV ({exc})")

    def check_localpv(self, kubectl: str, fd: int) -> None:
        def read(*args: str) -> object:
            return json.loads(
                subprocess.check_output(
                    [
                        kubectl,
                        "--kubeconfig",
                        f"/proc/self/fd/{fd}",
                        "get",
                        *args,
                        "-o",
                        "json",
                    ],
                    pass_fds=(fd,),
                    timeout=15,
                )
            )

        storage = read("storageclass", "backup-zfs-retain")
        expected: dict[str, object] = {
            "provisioner": DRIVER,
            "reclaimPolicy": "Retain",
            "volumeBindingMode": "WaitForFirstConsumer",
            "parameters": {
                "fstype": "zfs",
                "poolname": "backup-data",
                "compression": "lz4",
            },
        }
        for field, value in expected.items():
            self.assertEqual(
                authority.field(storage, field),
                value,
                f"Unexpected {field} on backup-zfs-retain",
            )
        node = read("csinode", "backup-cp1")
        drivers = authority.field(authority.field(node, "spec"), "drivers")
        self.assertTrue(
            isinstance(drivers, list)
            and any(
                authority.field(driver, "name") == DRIVER
                for driver in cast(list[object], drivers)
            ),
            f"{DRIVER} must be registered on backup-cp1",
        )
        for workload, field in (
            ("daemonset/zfs-localpv-node", "numberReady"),
            ("deployment/zfs-localpv-controller", "availableReplicas"),
        ):
            status = authority.field(read("-n", "openebs-zfs", workload), "status")
            self.assertEqual(
                authority.field(status, field),
                1,
                f"{workload} must have one ready instance",
            )

    def encrypted_volume_ready(self, name: str) -> None:
        try:
            ready = self.session.encrypted_volume_ready(name)
        except ValueError:
            self.fail(f"{name} must use LUKS2")
        self.assertTrue(ready, f"{name} must be ready with LUKS2")
