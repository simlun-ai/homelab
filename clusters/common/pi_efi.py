"""Verify or update the EFI preference on an assembled Pi OS mirror."""

import argparse
import ctypes
import os
import re
import tempfile
from pathlib import Path
from uuid import UUID

CHECKED = "PASS: verified the mirrored EFI partition and running boot image."
WRITTEN = "PASS: verified the new on-disk boot preference."
MS_RDONLY = 1
MS_NOSUID = 2
MS_NODEV = 4
MS_NOEXEC = 8
MD_DEVICE = re.compile(r"md[0-9]+")
RAID1_HEALTH = (
    ("level", "raid1"),
    ("raid_disks", "2"),
    ("degraded", "0"),
    ("sync_action", "idle"),
)
UKI = re.compile(r"talos-v[0-9]+\.[0-9]+\.[0-9]+(?:~[0-9]+)?\.efi", re.I)


def mirror_partition(partuuid: str) -> Path:
    link = Path("/host/dev/disk/by-partuuid") / str(UUID(partuuid))
    destination = link.readlink()
    device = (
        Path("/host") / destination.relative_to("/")
        if destination.is_absolute()
        else link.parent / destination
    ).resolve(strict=True)
    match = re.fullmatch(rf"/host/dev/({MD_DEVICE.pattern})p[0-9]+", str(device))
    if match is None or not device.is_block_device():
        raise ValueError("The running EFI partition must resolve to an MD block device")
    status = Path("/host/sys/class/block") / match[1] / "md"
    for key, expected in RAID1_HEALTH:
        if (status / key).read_text().strip() != expected:
            raise ValueError("The EFI partition's RAID1 mirror is not healthy and idle")
    return device


def disk_preference(text: str, entry: str) -> str:
    lines = [
        line
        for line in text.splitlines()
        if line.split(maxsplit=1)[:1] != ["preferred"]
    ]
    return "\n".join([*lines, f"preferred {entry.lower()}", ""])


def update_esp(partuuid: str, running: str, target: str | None) -> None:
    if not UKI.fullmatch(running) or (
        target is not None
        and (not UKI.fullmatch(target) or target.lower() == running.lower())
    ):
        raise ValueError("Expected distinct Talos boot image names")
    device = mirror_partition(partuuid)
    libc = ctypes.CDLL(None, use_errno=True)
    with tempfile.TemporaryDirectory(prefix="homelab-efi-") as temp:
        mountpoint = os.fsencode(temp)
        flags = MS_NOSUID | MS_NODEV | MS_NOEXEC
        if target is None:
            flags |= MS_RDONLY
        if libc.mount(
            os.fsencode(device), mountpoint, b"vfat", ctypes.c_ulong(flags), None
        ):
            raise OSError(ctypes.get_errno(), "Cannot mount the mirrored EFI partition")
        try:
            root = Path(temp)
            conf = root / "loader/loader.conf"
            original = conf.read_text(encoding="utf-8")
            images = root / "EFI/Linux"
            if not (images / running).is_file():
                raise ValueError(
                    "The running boot image is missing on the mirrored EFI partition"
                )
            if target is not None:
                if not (images / target).is_file():
                    raise ValueError(
                        "The staged boot image is missing on the mirrored EFI partition"
                    )
                desired = disk_preference(original, target)
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=conf.parent, delete=False
                ) as handle:
                    pending = Path(handle.name)
                    try:
                        handle.write(desired)
                        handle.flush()
                        os.fsync(handle.fileno())
                        handle.close()
                        pending.replace(conf)
                    finally:
                        pending.unlink(missing_ok=True)
                if conf.read_text(encoding="utf-8") != desired:
                    raise ValueError("EFI preference readback failed")
        finally:
            if libc.umount(mountpoint):
                raise OSError(
                    ctypes.get_errno(), "Cannot unmount the mirrored EFI partition"
                )
    print(WRITTEN if target else CHECKED, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("partuuid")
    parser.add_argument("running")
    parser.add_argument("target", nargs="?")
    args = parser.parse_args()
    update_esp(args.partuuid, args.running, args.target)


if __name__ == "__main__":
    main()
