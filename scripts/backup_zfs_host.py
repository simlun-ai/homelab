"""Create or inspect the Backup mirror from a Talos debug container."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

HOST = Path("/host")
POOL = "backup-data"
KEY = "/var/lib/backup-zfs/keys/data.key"
REPORT = "BACKUP_ZFS_STATUS "


def block_path(device: int) -> Path:
    return Path(f"/sys/dev/block/{os.major(device)}:{os.minor(device)}")


def check_key() -> None:
    path = HOST / KEY.lstrip("/")
    info = path.lstat()
    if (
        path.resolve(strict=True) != path
        or not stat.S_ISREG(info.st_mode)
        or (info.st_uid, info.st_gid) != (0, 0)
        or stat.S_IMODE(info.st_mode) != 0o600
        or info.st_size != 32
    ):
        raise ValueError("The installed ZFS key has unsafe metadata")
    mapper = (block_path(info.st_dev) / "dm/uuid").read_text().strip()
    if not (mapper.startswith("CRYPT-LUKS2-") and mapper.endswith("-luks2-EPHEMERAL")):
        raise ValueError("The installed ZFS key must be on encrypted EPHEMERAL")


def check_disk(link: str, target: str, size: int) -> None:
    path = HOST / link.lstrip("/")
    if not path.is_symlink() or path.resolve(strict=True) != HOST / "dev" / target:
        raise ValueError(f"Disk mapping changed for {link}")
    disk = path.stat()
    if not stat.S_ISBLK(disk.st_mode):
        raise ValueError(f"Expected a block device at {link}")
    device = block_path(disk.st_rdev)
    if (
        int((device / "size").read_text()) * 512 != size
        or (device / "ro").read_text().strip() != "0"
        or any((entry / "partition").is_file() for entry in device.iterdir())
        or any((device / "holders").iterdir())
    ):
        raise ValueError(f"Expected a whole, unused disk of {size} bytes at {link}")


def zfs_command(tool: str, *args: str) -> list[str]:
    return ["/usr/sbin/chroot", str(HOST), f"/usr/local/sbin/{tool}", *args]


def create_pool() -> None:
    size, first_link, first_disk, second_link, second_disk = sys.argv[2:]
    check_disk(first_link, first_disk, int(size))
    check_disk(second_link, second_disk, int(size))
    subprocess.run(
        zfs_command(
            "zpool",
            "create",
            "-o",
            "ashift=12",
            "-m",
            "none",
            "-O",
            "encryption=aes-256-gcm",
            "-O",
            "keyformat=raw",
            "-O",
            f"keylocation=file://{KEY}",
            POOL,
            "mirror",
            first_link,
            second_link,
        ),
        check=True,
    )


def main() -> None:
    try:
        check_key()
        if sys.argv[1:] != ["status"]:
            if len(sys.argv) != 7 or sys.argv[1] != "create":
                raise ValueError("Expected the Backup pool status or create action")
            create_pool()
        status = subprocess.check_output(
            zfs_command("zpool", "status", "-j", "--json-int", "-P", POOL), text=True
        )
        properties = subprocess.check_output(
            zfs_command(
                "zfs",
                "get",
                "-H",
                "-o",
                "property,value",
                "encryption,encryptionroot,keyformat,keylocation,keystatus,mountpoint",
                POOL,
            ),
            text=True,
        )
        # A marker separates structured output from the Talos image pull report.
        print(REPORT + json.dumps({"status": status, "properties": properties}))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"Backup ZFS operation failed: {exc}") from None


if __name__ == "__main__":
    main()
