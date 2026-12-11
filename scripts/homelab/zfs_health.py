"""Validate the health of an expected ZFS data mirror."""

import json
from typing import cast


def _object(value: object, description: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"ZFS status is missing {description}")
    return cast(dict[str, object], value)


def _require_zero_errors(vdev: dict[str, object], name: str) -> None:
    for counter in ("read_errors", "write_errors", "checksum_errors"):
        value = vdev.get(counter)
        if type(value) is not int:
            raise AssertionError(f"{name} has no numeric {counter} counter")
        if value:
            raise AssertionError(f"{name} reports {value} {counter.replace('_', ' ')}")


def _require_healthy(vdev: dict[str, object], name: str) -> None:
    # The JSON vdev state HEALTHY is displayed as ONLINE in text status.
    if vdev.get("state") not in ("HEALTHY", "ONLINE"):
        raise AssertionError(f"{name} is not online")
    _require_zero_errors(vdev, name)


def check_mirrored_pool(
    status: bytes, pool_name: str, member_ids: tuple[str, str]
) -> None:
    """Check nested output from zpool status -j --json-int -P."""
    try:
        report = _object(json.loads(status), "the status object")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AssertionError("zpool status did not return valid JSON") from None

    pools = _object(report.get("pools"), "the pool list")
    if pool_name not in pools:
        raise AssertionError(f"{pool_name} is not imported")
    pool = _object(pools[pool_name], pool_name)
    if pool.get("state") != "ONLINE":
        raise AssertionError(f"{pool_name} is not online")
    count = pool.get("error_count")
    if type(count) is not int:
        raise AssertionError(f"{pool_name} has no numeric data error count")
    if count:
        raise AssertionError(f"{pool_name} reports {count} known data errors")

    roots = _object(pool.get("vdevs"), "the pool root")
    root = _object(roots.get(pool_name), "the pool root")
    _require_zero_errors(root, pool_name)

    top_level = _object(root.get("vdevs"), "the data vdevs")
    if len(top_level) != 1:
        raise AssertionError(f"{pool_name} must contain one data mirror")
    mirror = _object(next(iter(top_level.values())), "the data mirror")
    if mirror.get("vdev_type") != "mirror":
        raise AssertionError(f"{pool_name} must contain one data mirror")
    _require_healthy(mirror, f"{pool_name} mirror")

    members = _object(mirror.get("vdevs"), "the mirror members")
    if len(members) != len(member_ids):
        raise AssertionError(f"{pool_name} must contain both assigned mirror members")
    seen: set[str] = set()
    for entry in members.values():
        disk = _object(entry, "a mirror member")
        if disk.get("vdev_type") != "disk":
            raise AssertionError(f"{pool_name} mirror contains a non-disk member")

        # The device ID also identifies a member whose path changed on import.
        found = [
            member
            for member in member_ids
            if disk.get("devid") == member
            or disk.get("path") == f"/dev/disk/by-id/{member}"
        ]
        if len(found) != 1 or found[0] in seen:
            raise AssertionError(
                f"{pool_name} mirror does not match the assigned disks"
            )
        seen.add(found[0])
        _require_healthy(disk, found[0])
