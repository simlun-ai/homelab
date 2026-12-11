"""Exercise the Backup smoke suite with disposable Talos responses."""

import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "clusters/backup/smoke-tests"),
    str(ROOT / "clusters/common"),
]
import backup_storage_checks  # noqa: E402
import backup_talos_checks  # noqa: E402
import upgrade  # noqa: E402

import backup_talos_install as install  # noqa: E402
from homelab import smoke  # noqa: E402


def responses() -> dict[tuple[str, ...], bytes]:
    version, _ = install.install_release.read(install.SCOPE, install.SCHEMATIC)
    schematic = upgrade.schematic.read_id(install.SCHEMATIC)
    return {
        ("version",): f"Client:\n  Tag: v0.0.0\nServer:\n  Tag: {version}\n".encode(),
        (
            "get",
            "systeminformation",
            "-o",
            "yaml",
        ): f"spec: {{uuid: {install.NODE_UUID}}}".encode(),
        (
            "get",
            upgrade.SCHEMATIC_TYPE,
            "image-factory-schematic",
            "-o",
            "yaml",
        ): f"spec: {{schematicId: {schematic}}}".encode(),
        (
            "get",
            "SystemDisks.block.talos.dev",
            "system-disk",
            "-o",
            "yaml",
        ): b"spec: {diskID: md127}",
        ("read", "/sys/class/block/md127/md/level"): b"raid1\n",
        ("read", "/sys/class/block/md127/md/raid_disks"): b"2\n",
        ("read", "/sys/class/block/md127/md/degraded"): b"0\n",
        ("read", "/sys/class/block/md127/md/sync_action"): b"idle\n",
        (
            "get",
            "volumestatus",
            "STATE",
            "-o",
            "yaml",
        ): b"spec: {phase: ready, encryptionProvider: luks2}",
        (
            "get",
            "volumestatus",
            "EPHEMERAL",
            "-o",
            "yaml",
        ): b"spec: {phase: ready, encryptionProvider: luks2}",
    }


def run_with(replies: dict[tuple[str, ...], bytes]) -> tuple[smoke.SmokeResult, str]:
    output = StringIO()

    def read(*args: str) -> bytes:
        return replies[args]

    with patch.object(upgrade.Talos, "read", side_effect=read), redirect_stdout(output):
        result = smoke.run_checks(
            upgrade.Talos([], -1),
            backup_talos_checks.BackupTalosNode,
            backup_storage_checks.BackupStorage,
        )
    return result, output.getvalue()


class BackupSmokeTests(unittest.TestCase):
    def test_running_installation_passes_all_checks(self) -> None:
        result, output = run_with(responses())
        self.assertTrue(result.wasSuccessful(), output)
        self.assertEqual(result.testsRun, 6)
        self.assertEqual(output.count("PASS"), 6)

    def test_degraded_mirror_and_unencrypted_volume_report_separate_failures(
        self,
    ) -> None:
        replies = responses()
        replies["read", "/sys/class/block/md127/md/degraded"] = b"1\n"
        replies["get", "volumestatus", "STATE", "-o", "yaml"] = (
            b"spec: {phase: ready, encryptionProvider: none}"
        )
        result, output = run_with(replies)
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(len(result.failures), 2)
        self.assertIn("degraded must be 0", output)
        self.assertIn("STATE must use LUKS2", output)
        self.assertIn("PASS  BackupStorage / ephemeral volume ready with luks2", output)
