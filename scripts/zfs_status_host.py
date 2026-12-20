"""Report OpenZFS status from inside the Talos maintenance container."""

import os
import shlex
import subprocess
import sys
from collections import defaultdict
from datetime import UTC, datetime

COMMANDS = (
    ("zpool", "status", "-P"),
    (
        "zpool",
        "list",
        "-Hp",
        "-o",
        "name,health,size,allocated,free,capacity,fragmentation",
    ),
    (
        "zfs",
        "list",
        "-Hp",
        "-t",
        "filesystem,volume",
        "-o",
        "name,type,used,available,referenced,usedbysnapshots,keystatus,mounted,mountpoint",
    ),
    ("zfs", "list", "-Hp", "-t", "snapshot", "-o", "name,creation,used,referenced"),
)
COMPLETE = "__HOMELAB_ZFS_STATUS_COMPLETE__"


def query(command: tuple[str, ...]) -> str | None:
    print(f"\n$ {shlex.join(command)}", flush=True)
    tool, *args = command
    try:
        result = subprocess.run(
            ["/usr/sbin/chroot", "/host", f"/usr/local/sbin/{tool}", *args],
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
            env=dict(os.environ, LC_ALL="C"),
        )
    except OSError as exc:
        print(f"Could not run command. {exc}")
        return None
    for output in (result.stdout, result.stderr):
        if output:
            print(output, end="" if output.endswith("\n") else "\n")
    if not result.returncode:
        return result.stdout
    if (
        command == COMMANDS[1]
        and result.returncode == 1
        and not result.stdout
        and result.stderr.strip() == "no pools available"
    ):
        return ""
    print(f"Command exited with status {result.returncode}.")
    return None


def size(value: str) -> str:
    if value == "-":
        return value
    amount = float(int(value))
    if amount < 1024:
        return f"{amount:.0f} B"
    for unit in ("KiB", "MiB", "GiB", "TiB", "PiB", "EiB"):
        amount /= 1024
        if amount < 1024 or unit == "EiB":
            return f"{amount:.1f} {unit}"
    raise AssertionError("Unexpected ZFS size")


def percent(value: str) -> str:
    return value + "%" if value.isdecimal() else value


def table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
    widths = [max(map(len, column)) for column in zip(headers, *rows, strict=True)]
    for row in (headers, *rows):
        print(
            "  ".join(
                value.ljust(width) for value, width in zip(row, widths, strict=True)
            ).rstrip()
        )


def print_pools(pools: str | None, status: str | None) -> None:
    print("\nPools")
    if pools is None:
        print("Capacity report unavailable.")
    elif not pools:
        print("No imported pools.")
    else:
        rows: list[tuple[str, ...]] = []
        for line in pools.splitlines():
            name, health, total, used, free, capacity, fragmentation = line.split("\t")
            rows.append(
                (
                    name,
                    health,
                    size(total),
                    size(used),
                    size(free),
                    percent(capacity),
                    percent(fragmentation),
                )
            )
        table(("Pool", "Health", "Size", "Allocated", "Free", "Capacity", "Frag"), rows)

    if status:
        for line in status.splitlines():
            label, _, value = line.strip().partition(":")
            if label == "pool":
                print(f"  {value.strip()}")
            elif label in ("scan", "errors"):
                print(f"    {label.capitalize()}  {value.strip()}")


def print_datasets(datasets: str | None) -> None:
    print("\nFilesystems and volumes")
    if datasets is None:
        print("Dataset report unavailable.")
    elif not datasets:
        print("No filesystems or volumes.")
    else:
        rows: list[tuple[str, ...]] = []
        for line in datasets.splitlines():
            name, kind, used, available, referenced, snap_used, key, mounted, _ = (
                line.split("\t", 8)
            )
            rows.append(
                (
                    kind,
                    size(used),
                    size(available),
                    size(referenced),
                    size(snap_used),
                    key,
                    mounted,
                    name,
                )
            )
        table(
            (
                "Type",
                "Used",
                "Available",
                "Referenced",
                "Snapshot space",
                "Key",
                "Mounted",
                "Dataset",
            ),
            rows,
        )


def print_snapshots(snapshots: str | None) -> None:
    print("\nSnapshots")
    if snapshots is None:
        print("Snapshot report unavailable.")
        return
    if not snapshots:
        print("No snapshots.")
        return
    by_dataset: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for line in snapshots.splitlines():
        name, created, _, _ = line.split("\t")
        dataset, tag = name.rsplit("@", 1)
        by_dataset[dataset].append((int(created), tag))
    print(f"Total snapshots  {sum(map(len, by_dataset.values()))}")
    rows: list[tuple[str, ...]] = []
    for dataset, entries in sorted(by_dataset.items()):
        created, tag = max(entries)
        date = datetime.fromtimestamp(created, UTC).strftime("%Y-%m-%d %H:%M")
        rows.append((str(len(entries)), date, dataset, tag))
    table(("Count", "Latest (UTC)", "Dataset", "Latest snapshot"), rows)


def main(scope: str) -> int:
    status, pools, datasets, snapshots = (query(command) for command in COMMANDS)
    print(f"\nZFS summary for {scope.capitalize()}")
    try:
        print_pools(pools, status)
        print_datasets(datasets)
        print_snapshots(snapshots)
    except (ValueError, OverflowError) as exc:
        print(f"Could not summarize the OpenZFS output. {exc}")
        return 1
    if None in (status, pools, datasets, snapshots):
        print("\nReport incomplete. See the command output above.")
        return 1
    print(COMPLETE)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
