"""Check Trust's encrypted ZFS data mirror."""

from typing import Literal

from smoke_support import TrustCase

from homelab.zfs_health import check_mirrored_pool

POOL = "trust-data"
MEMBERS = (
    "ata-Fanxiang_S101_128GB_26060780625001902-part1",
    "ata-Patriot_P220_128GB_P220HHBB251201003962-part1",
)


class ZfsPool(TrustCase):
    def read_zfs(self, tool: Literal["zpool", "zfs"], *args: str) -> bytes:
        # Use the same host root the OpenEBS plugin uses for its ZFS wrapper.
        try:
            return self.session.kubectl(
                "-n",
                "openebs-zfs",
                "exec",
                "daemonset/zfs-localpv-node",
                "-c",
                "openebs-zfs-plugin",
                "--",
                "chroot",
                "/host",
                f"/usr/local/sbin/{tool}",
                *args,
            )
        except AssertionError as exc:
            self.fail(f"Could not run {tool} through the Trust ZFS node plugin ({exc})")

    def test_trust_data_mirror_online_without_errors(self) -> None:
        status = self.read_zfs("zpool", "status", "-j", "--json-int", "-P")
        check_mirrored_pool(status, POOL, MEMBERS)

    def test_trust_data_encryption_key_available(self) -> None:
        key_status = self.read_zfs("zfs", "get", "-H", "-o", "value", "keystatus", POOL)
        self.assertTrue(
            key_status.strip() == b"available",
            f"{POOL} encryption key must be available",
        )
