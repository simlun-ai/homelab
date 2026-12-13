"""Verify Trust's pool checks with representative OpenZFS JSON."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "clusters/trust/smoke-tests")
)
import zfs_pool  # noqa: E402
from smoke_support import TrustSession  # noqa: E402

from homelab.zfs_health import check_mirrored_pool  # noqa: E402

ZERO_ERRORS = {"read_errors": 0, "write_errors": 0, "checksum_errors": 0}


def pool_status(
    *,
    pool_state: str = "ONLINE",
    mirror_type: str = "mirror",
    first_disk: str | None = None,
    first_state: str = "HEALTHY",
    first_checksum_errors: int = 0,
    data_errors: int = 0,
    pool_name: str = zfs_pool.POOL,
    members: tuple[str, str] = zfs_pool.MEMBERS,
) -> bytes:
    first_disk = first_disk or members[0]
    second_disk = members[1]
    disks = {
        first_disk: {
            "vdev_type": "disk",
            "state": first_state,
            "path": f"/dev/disk/by-id/{first_disk}",
            **ZERO_ERRORS,
            "checksum_errors": first_checksum_errors,
        },
        second_disk: {
            "vdev_type": "disk",
            "state": "HEALTHY",
            "path": "/dev/sdc1",
            "devid": second_disk,
            **ZERO_ERRORS,
        },
    }
    pool = {
        "state": pool_state,
        "error_count": data_errors,
        "vdevs": {
            pool_name: {
                **ZERO_ERRORS,
                "vdevs": {
                    "mirror-0": {
                        "vdev_type": mirror_type,
                        "state": "HEALTHY",
                        **ZERO_ERRORS,
                        "vdevs": disks,
                    }
                },
            },
        },
    }
    return json.dumps({"pools": {pool_name: pool}}).encode()


class TrustZfsSmokeTests(unittest.TestCase):
    def test_reads_pool_status_from_existing_node_plugin(self) -> None:
        with patch.object(TrustSession, "kubectl", return_value=pool_status()) as query:
            case = zfs_pool.ZfsPool(
                "test_trust_data_mirror_online_without_errors", TrustSession()
            )
            case.test_trust_data_mirror_online_without_errors()
        query.assert_called_once_with(
            "-n",
            "openebs-zfs",
            "exec",
            "daemonset/zfs-localpv-node",
            "-c",
            "openebs-zfs-plugin",
            "--",
            "chroot",
            "/host",
            "/usr/local/sbin/zpool",
            "status",
            "-j",
            "--json-int",
            "-P",
        )

    def test_rejects_missing_unhealthy_or_unexpected_pool_state(self) -> None:
        situations = (
            (b'{"pools": {}}', "trust-data is not imported"),
            (pool_status(pool_state="DEGRADED"), "trust-data is not online"),
            (pool_status(mirror_type="raidz"), "must contain one data mirror"),
            (
                pool_status(first_disk="unexpected-part1"),
                "does not match the assigned disks",
            ),
            (pool_status(first_state="OFFLINE"), "part1 is not online"),
            (pool_status(first_checksum_errors=1), "reports 1 checksum errors"),
            (pool_status(data_errors=1), "reports 1 known data errors"),
        )
        for status, failure in situations:
            with (
                self.subTest(failure=failure),
                self.assertRaisesRegex(AssertionError, failure),
            ):
                check_mirrored_pool(status, zfs_pool.POOL, zfs_pool.MEMBERS)

    def test_reports_unavailable_key_independently_of_the_pool(self) -> None:
        with patch.object(
            TrustSession, "kubectl", return_value=b"unavailable\n"
        ) as query:
            case = zfs_pool.ZfsPool(
                "test_trust_data_encryption_key_available", TrustSession()
            )
            with self.assertRaisesRegex(
                AssertionError, "encryption key must be available"
            ):
                case.test_trust_data_encryption_key_available()
        query.assert_called_once_with(
            "-n",
            "openebs-zfs",
            "exec",
            "daemonset/zfs-localpv-node",
            "-c",
            "openebs-zfs-plugin",
            "--",
            "chroot",
            "/host",
            "/usr/local/sbin/zfs",
            "get",
            "-H",
            "-o",
            "value",
            "keystatus",
            "trust-data",
        )
