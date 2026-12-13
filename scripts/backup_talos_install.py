"""Install and bootstrap Backup using the wrapped Talos identity."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import cast

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_zfs_host as data_pool
from homelab.talos import (
    authority,
    bootstrap,
    config,
    credentials,
    install_release,
    maintenance,
)
from homelab.zfs_health import check_mirrored_pool

ROOT = Path(__file__).resolve().parents[1]
SCOPE = ROOT / "clusters/backup"
RENDERED = SCOPE / "talos/rendered/backup-cp1.yaml"
RECORD = ROOT / "secrets/wrapped/backup-talos-bootstrap.json"
KEY_ID = "homelab/v1/backup/talos/bootstrap/r1"
NODE = "10.10.0.15"
# Verified in Talos maintenance mode and used for the KMS registration.
NODE_UUID = "038e1b94-a0f6-11e4-9c0a-9d5496c01100"
ENDPOINT = f"https://{NODE}:6443"
DATA_DISK_LINKS = (
    "/dev/disk/by-id/usb-Seagate_Expansion_HDD_00000000NAC6HP6W-0:0",
    "/dev/disk/by-id/usb-Seagate_Expansion_SW_00000000NAC85XEH-0:0",
)
DATA_DISK_BYTES = 8_001_563_221_504
CLUSTER_ACTIONS = (
    "bootstrap",
    "reboot",
    "health",
    "storage-inventory",
    "storage-wipe",
    "zfs-pool-create",
    "config-preview",
    "config-apply",
)


def generate(talosctl: str, bundle: bytes) -> bytes:
    version, image = install_release.read(SCOPE)
    return config.generate_machine_config(
        talosctl,
        bundle,
        "controlplane",
        cluster="backup",
        endpoint=ENDPOINT,
        talos_version=version,
        kubernetes_version=bootstrap.cluster_version("kubernetes", SCOPE),
        public_args=[
            "--install-image",
            image,
            "--config-patch-control-plane",
            f"@{RENDERED}",
        ],
    )


def maintenance_query(talosctl: str, resource: str) -> bytes:
    return bootstrap.capture_bundle(
        [talosctl, "get", resource, "--insecure", "--nodes", NODE, "-o", "yaml"],
        timeout=20,
    )


def check_install_target(talosctl: str, machine: bytes) -> None:
    observed = authority.field(
        authority.field(
            yaml.safe_load(maintenance_query(talosctl, "systeminformation")), "spec"
        ),
        "uuid",
    )
    if not isinstance(observed, str) or observed.lower() != NODE_UUID:
        raise bootstrap.PreflightError(
            "Maintenance node does not match the verified Backup UUID"
        )

    documents: list[object] = list(yaml.safe_load_all(machine))
    selector = authority.field(
        authority.field(
            authority.field(
                next(
                    cast(dict[str, object], doc)
                    for doc in documents
                    if isinstance(doc, dict)
                    and cast(dict[str, object], doc).get("kind") == "RAIDArrayConfig"
                ),
                "provisioning",
            ),
            "volumeSelector",
        ),
        "match",
    )
    member = r'"(/dev/disk/by-id/[^"\s]+)" in disk\.symlinks'
    match = (
        re.fullmatch(rf"{member}\s*\|\|\s*{member}", selector)
        if isinstance(selector, str)
        else None
    )
    if match is None or match[1] == match[2]:
        raise bootstrap.PreflightError(
            "Backup RAID selector must name two exact disk links"
        )
    first, second = match.groups()
    first_disks: list[str] = []
    second_disks: list[str] = []
    disks: list[object] = list(yaml.safe_load_all(maintenance_query(talosctl, "disks")))
    for disk in disks:
        spec = authority.field(disk, "spec")
        links = authority.field(spec, "symlinks")
        device = authority.field(spec, "dev_path")
        if not isinstance(links, list) or not isinstance(device, str):
            continue
        if first in links:
            first_disks.append(device)
        if second in links:
            second_disks.append(device)
    if len(first_disks) != 1 or len(second_disks) != 1 or first_disks == second_disks:
        raise bootstrap.PreflightError(
            "Backup's two selected OS disks were not found uniquely"
        )
    print(f"Verified Backup UUID and both OS disks at {NODE}.", flush=True)


def recover_identity(unwrap: str) -> bytes:
    print("Touch the YubiKey when prompted to recover the Backup identity.", flush=True)
    with bootstrap.hsm_progress_terminal() as terminal:
        return bootstrap.recover_bundle(
            unwrap, record=RECORD, key_id=KEY_ID, stderr=terminal
        )


def issue_client(talosctl: str, bundle: bytes, ram_root: Path) -> bytes:
    ca, key = authority.talos_ca(bundle)
    return credentials.issue(talosctl, ca, key, ram_root, context="backup", node=NODE)


def get_kubeconfig(ram_root: Path) -> bytes:
    bootstrap.require_private_repository(root=ROOT, record=RECORD)
    talosctl = bootstrap.executable(SCOPE / "bin/talosctl", "talosctl")
    unwrap = bootstrap.executable(
        Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
    )
    client = issue_client(talosctl, recover_identity(unwrap), ram_root)
    with config.memory_file(client) as fd:
        command = authenticated_command(talosctl, fd)
        verify_backup_node(command, fd)
        return config.kubernetes_client(command, fd)


def authenticated_command(talosctl: str, fd: int) -> list[str]:
    return [
        talosctl,
        "--talosconfig",
        f"/proc/self/fd/{fd}",
        "--nodes",
        NODE,
        "--endpoints",
        NODE,
    ]


def check_volumes(talosctl: str, bundle: bytes, ram_root: Path) -> bool:
    client = issue_client(talosctl, bundle, ram_root)
    ready = True
    with config.memory_file(client) as fd:
        for name in ("STATE", "EPHEMERAL"):
            report = bootstrap.capture_bundle(
                [
                    *authenticated_command(talosctl, fd),
                    "get",
                    "volumestatus",
                    name,
                    "-o",
                    "yaml",
                ],
                timeout=20,
                pass_fds=(fd,),
            )
            spec = authority.field(yaml.safe_load(report), "spec")
            phase = authority.field(spec, "phase")
            provider = (
                cast(dict[str, object], spec).get("encryptionProvider")
                if isinstance(spec, dict)
                else None
            )
            if phase != "ready" or provider != "luks2":
                print(f"{name}: encrypted volume is not ready", file=sys.stderr)
                ready = False
            else:
                print(f"{name}: ready (LUKS2)")
    return ready


def authenticated_resource(command: list[str], fd: int, resource: str) -> bytes:
    try:
        return bootstrap.capture_bundle(
            [*command, "get", resource, "-o", "yaml"],
            timeout=20,
            pass_fds=(fd,),
            stderr=2,
        )
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        raise bootstrap.PreflightError(f"Unable to read Backup {resource}") from exc


def verify_backup_node(command: list[str], fd: int) -> None:
    report = authenticated_resource(command, fd, "systeminformation")
    observed = authority.field(authority.field(yaml.safe_load(report), "spec"), "uuid")
    if not isinstance(observed, str) or observed.lower() != NODE_UUID:
        raise bootstrap.PreflightError(
            "Responding node does not match the verified Backup UUID"
        )


def data_disk_targets(report: bytes) -> list[str]:
    disks: list[object] = list(yaml.safe_load_all(report))
    targets: list[str] = []
    for link in DATA_DISK_LINKS:
        matches: list[str] = []
        for disk in disks:
            value = authority.field(disk, "spec")
            if not isinstance(value, dict):
                raise bootstrap.PreflightError("Unexpected Backup disk inventory entry")
            spec = cast(dict[str, object], value)
            links = spec.get("symlinks")
            if not isinstance(links, list) or link not in cast(list[object], links):
                continue
            name = authority.field(authority.field(disk, "metadata"), "id")
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"sd[a-z]+", name)
                or spec.get("dev_path") != f"/dev/{name}"
                or spec.get("size") != DATA_DISK_BYTES
                or spec.get("transport") != "usb"
            ):
                raise bootstrap.PreflightError(f"Unexpected data disk at {link}")
            matches.append(name)
        if len(matches) != 1 or matches[0] in targets:
            raise bootstrap.PreflightError(f"Expected one distinct data disk at {link}")
        targets.append(matches[0])
    return targets


def wipe_data_disks(command: list[str], fd: int) -> None:
    targets = data_disk_targets(authenticated_resource(command, fd, "disks"))
    partition_report = authenticated_resource(
        command, fd, "BlockDevices.block.talos.dev"
    )
    partitions: list[str] = []
    device_rows: list[object] = list(yaml.safe_load_all(partition_report))
    for device in device_rows:
        value = authority.field(device, "spec")
        if not isinstance(value, dict):
            raise bootstrap.PreflightError("Unexpected Backup block device entry")
        spec = cast(dict[str, object], value)
        if spec.get("type") != "partition":
            continue
        parent = spec.get("parent")
        if not isinstance(parent, str) or not parent:
            raise bootstrap.PreflightError(
                "Talos reported a partition without a parent"
            )
        if parent not in targets:
            continue
        number = spec.get("partitionNumber")
        name = authority.field(authority.field(device, "metadata"), "id")
        if type(number) is not int or number < 1 or name != f"{parent}{number}":
            raise bootstrap.PreflightError(f"Unexpected data partition on {parent}")
        partitions.append(f"{parent}{number}")

    # Talos resolves kernel names, so keep the enclosures connected throughout.
    wipe = [*command, "wipe", "disk", "--method=FAST"]
    if partitions:
        print(f"Clearing partition signatures on {', '.join(partitions)}", flush=True)
        subprocess.run([*wipe, *partitions], pass_fds=(fd,), check=True, timeout=60)
    print(f"Clearing disk signatures on {', '.join(targets)}", flush=True)
    subprocess.run([*wipe, *targets], pass_fds=(fd,), check=True, timeout=60)
    print("PASS: Talos completed the signature wipe on both Seagate disks.")


def check_blank_data_disks(report: bytes, targets: list[str]) -> None:
    seen: set[str] = set()
    for row in yaml.safe_load_all(report):
        value = authority.field(row, "spec")
        if not isinstance(value, dict):
            raise bootstrap.PreflightError("Unexpected discovered volume entry")
        spec = cast(dict[str, object], value)
        if spec.get("parent") in targets:
            raise bootstrap.PreflightError("A Backup data disk has existing partitions")
        name = authority.field(authority.field(row, "metadata"), "id")
        if not isinstance(name, str) or name not in targets:
            continue
        if (
            name in seen
            or spec.get("type") != "disk"
            or spec.get("dev_path") != f"/dev/{name}"
            or spec.get("size") != DATA_DISK_BYTES
            or spec.get("name") != ""
            or any(spec.get(field) for field in ("uuid", "label", "partition_uuid"))
        ):
            raise bootstrap.PreflightError(f"Expected a blank data disk at {name}")
        seen.add(name)
    if seen != set(targets):
        raise bootstrap.PreflightError(
            "Talos did not report both blank Backup data disks"
        )


def verify_data_pool(command: list[str], fd: int, *args: str) -> None:
    try:
        output = maintenance.debug_python(
            command,
            fd,
            maintenance.python_image(SCOPE),
            Path(data_pool.__file__),
            *args,
            namespace="cri",
        )
    except subprocess.CalledProcessError as exc:
        if exc.output:
            print(exc.output.decode(errors="replace").strip(), file=sys.stderr)
        raise AssertionError("The authenticated Backup ZFS operation failed") from None
    reports = [
        line.removeprefix(data_pool.REPORT)
        for line in output.decode().splitlines()
        if line.startswith(data_pool.REPORT)
    ]
    if len(reports) != 1:
        raise AssertionError("Backup did not return a ZFS verification report")
    report: object = json.loads(reports[0])
    status = authority.field(report, "status")
    properties = authority.field(report, "properties")
    if not isinstance(status, str) or not isinstance(properties, str):
        raise AssertionError("Unexpected Backup ZFS status format")
    first, second = DATA_DISK_LINKS
    members = (Path(first).name + "-part1", Path(second).name + "-part1")
    check_mirrored_pool(status.encode(), data_pool.POOL, members)
    rows = dict(line.split("\t", 1) for line in properties.splitlines())
    for name, value in {
        "encryption": "aes-256-gcm",
        "encryptionroot": data_pool.POOL,
        "keyformat": "raw",
        "keylocation": f"file://{data_pool.KEY}",
        "keystatus": "available",
        "mountpoint": "none",
    }.items():
        if rows.get(name) != value:
            raise AssertionError(f"{data_pool.POOL} must report {name}={value}")


def create_data_pool(command: list[str], fd: int) -> None:
    targets = data_disk_targets(authenticated_resource(command, fd, "disks"))
    check_blank_data_disks(
        authenticated_resource(command, fd, "discoveredvolumes"), targets
    )
    arguments = ["create", str(DATA_DISK_BYTES)]
    for link, disk in zip(DATA_DISK_LINKS, targets, strict=True):
        print(f"Verified blank data disk {link} at /dev/{disk}.", flush=True)
        arguments.extend((link, disk))
    try:
        verify_data_pool(command, fd, *arguments)
    except (
        AssertionError,
        KeyError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ) as exc:
        raise bootstrap.PreflightError(
            f"{exc}. Check the running pool with smoke-test and inspect storage-inventory before retrying"
        ) from exc
    print(
        f"PASS: {data_pool.POOL} is online on both Seagates with its encryption key available."
    )


def config_documents(
    content: str | bytes,
) -> dict[tuple[str, str, str], dict[str, object]]:
    result: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in yaml.safe_load_all(content):
        if not isinstance(row, dict):
            raise ValueError("Expected a Talos configuration document")
        document = cast(dict[str, object], row)
        identity = (
            str(document.get("apiVersion", document.get("version", ""))),
            str(document.get("kind", "machine/cluster")),
            str(document.get("name", "")),
        )
        if identity in result:
            raise ValueError("Duplicate Talos configuration document")
        result[identity] = document
    if not result:
        raise ValueError("Empty Talos machine configuration")
    return result


def config_changes(current: str, desired: bytes) -> list[str]:
    live, target = config_documents(current), config_documents(desired)
    changes: list[str] = []
    for identity, document in target.items():
        _, kind, name = identity
        label = f"{kind} {name}".rstrip()
        if identity not in live:
            changes.append(f"Add {label}")
            continue
        existing = live[identity]
        for field in sorted(existing.keys() | document.keys()):
            if (
                field in existing
                and field in document
                and existing[field] == document[field]
            ):
                continue
            if kind == "KubeNodeConfig" and field == "taints":
                before, after = existing.get(field, {}), document.get(field, {})
                if isinstance(before, dict) and isinstance(after, dict):
                    before_taints = cast(dict[str, object], before)
                    control_plane = "node-role.kubernetes.io/control-plane"
                    if (
                        before_taints.get(control_plane) == "NoSchedule"
                        and {
                            key: value
                            for key, value in before_taints.items()
                            if key != control_plane
                        }
                        == after
                    ):
                        changes.append(
                            f"Remove {control_plane}: NoSchedule from {label}"
                        )
                        continue
            changes.append(
                f"Update {label}.{field}"
                if field in document
                else f"Remove an undeclared field from {label}"
            )
    removed = len(live.keys() - target.keys())
    if removed:
        changes.append(f"Remove {removed} undeclared configuration document(s)")
    return changes


def reconcile_config(
    command: list[str], fd: int, machine: bytes, *, preview: bool
) -> None:
    verify_backup_node(command, fd)
    installed = yaml.safe_load(
        authenticated_resource(command, fd, "SystemDisks.block.talos.dev")
    )
    disk = authority.field(authority.field(installed, "spec"), "diskID")
    if not isinstance(disk, str) or not re.fullmatch(r"md\d+", disk):
        raise bootstrap.PreflightError(
            "Backup must be running from its installed OS mirror"
        )
    config.validate_machine(command[0], machine)

    def live_config() -> str:
        report = bootstrap.capture_bundle(
            [*command, "get", "machineconfig", "v1alpha1", "-o", "yaml"],
            timeout=20,
            pass_fds=(fd,),
        )
        body = authority.field(yaml.safe_load(report), "spec")
        if not isinstance(body, str):
            raise bootstrap.PreflightError(
                "Talos did not return the full live machine config"
            )
        return body

    changes = config_changes(live_config(), machine)
    if not changes:
        print("PASS: Backup's machine configuration matches the repository.")
        return
    config.reconcile_machine(command, fd, machine, preview=True)
    print("Backup Talos configuration changes (field values omitted):", flush=True)
    for change in changes:
        print(f"  {change}", flush=True)
    if not preview:
        config.reconcile_machine(command, fd, machine, preview=False)
        if config_changes(live_config(), machine):
            raise bootstrap.PreflightError(
                "Backup's live configuration still differs after apply"
            )
        print("PASS: Backup's live configuration matches the repository after apply.")


def run_cluster_action(
    talosctl: str, bundle: bytes, ram_root: Path, action: str
) -> None:
    client = issue_client(talosctl, bundle, ram_root)
    with config.memory_file(client) as fd:
        command = authenticated_command(talosctl, fd)
        if action == "bootstrap":
            verify_backup_node(command, fd)
            subprocess.run(
                [*command, "bootstrap"], pass_fds=(fd,), check=True, timeout=60
            )
            print("PASS: Talos accepted the bootstrap request for backup-cp1.")
        elif action == "reboot":
            verify_backup_node(command, fd)
            print("Requesting a power-cycle reboot of backup-cp1.", flush=True)
            subprocess.run(
                [*command, "reboot", "--mode=powercycle", "--wait", "--timeout=20m"],
                pass_fds=(fd,),
                check=True,
                timeout=1230,
            )
            print("PASS: Talos verified a fresh boot of backup-cp1.")
        elif action == "health":
            subprocess.run(
                [
                    *command,
                    "health",
                    f"--control-plane-nodes={NODE}",
                    "--wait-timeout=5m",
                ],
                pass_fds=(fd,),
                check=True,
                timeout=315,
            )
        elif action == "storage-wipe":
            verify_backup_node(command, fd)
            wipe_data_disks(command, fd)
        elif action == "zfs-pool-create":
            verify_backup_node(command, fd)
            create_data_pool(command, fd)
        elif action in ("config-preview", "config-apply"):
            reconcile_config(
                command,
                fd,
                generate(talosctl, bundle),
                preview=action == "config-preview",
            )
        else:
            for label, arguments in (
                ("Disks and stable device links", ("get", "disks", "-o", "yaml")),
                ("Discovered volumes and signatures", ("get", "discoveredvolumes")),
                ("Running Talos extensions", ("get", "extensions")),
            ):
                print(label, flush=True)
                subprocess.run(
                    [*command, *arguments], pass_fds=(fd,), check=True, timeout=20
                )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("enroll", "validate", "apply", "status", *CLUSTER_ACTIONS),
    )
    parser.add_argument("--talosctl", type=Path, required=True)
    parser.add_argument("--hsm-tool", type=Path, required=True)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    stage = "workstation and wrapped-record preflight"
    try:
        bootstrap.harden()
        bootstrap.require_private_repository(root=ROOT, record=RECORD)
        talosctl = bootstrap.executable(args.talosctl, "talosctl")
        hsm_tool = bootstrap.executable(args.hsm_tool, "homelab-wrap/unwrap")
        if args.action == "enroll":
            if os.path.lexists(RECORD):
                raise bootstrap.PreflightError("Backup bootstrap record already exists")
            stage = "Backup identity generation and wrapping"
            print(
                "Touch the YubiKey when prompted to enroll the Backup identity.",
                flush=True,
            )
            with bootstrap.hsm_progress_terminal() as terminal:
                bootstrap.wrap_bundle(
                    bootstrap.generate_secrets(
                        talosctl, bootstrap.cluster_version("talos", SCOPE)
                    ),
                    hsm_tool,
                    record=RECORD,
                    key_id=KEY_ID,
                    stderr=terminal,
                )
            print("Verified encrypted Backup bootstrap record created.")
            return 0
        stage = "Backup identity recovery"
        if args.action == "status" or args.action in CLUSTER_ACTIONS:
            with credentials.ram_directory(args.ram_root):
                pass
        bundle = recover_identity(hsm_tool)
        if args.action == "status":
            stage = "authenticated encrypted volume status"
            return 0 if check_volumes(talosctl, bundle, args.ram_root) else 1
        if args.action in CLUSTER_ACTIONS:
            stage = f"authenticated {args.action}"
            if args.action == "reboot":
                stage += ". Check the console and run smoke-test before retrying"
            run_cluster_action(talosctl, bundle, args.ram_root, args.action)
            return 0
        stage = "in-memory configuration generation and strict validation"
        machine = generate(talosctl, bundle)
        config.validate_machine(talosctl, machine)
        print("PASS: native strict metal-mode validation for Backup.", flush=True)
        if args.action == "apply":
            stage = "maintenance UUID and disk identity preflight"
            check_install_target(talosctl, machine)
            stage = "installation apply. Check the console before retrying"
            config.apply_install(talosctl, machine, node=NODE)
            print(
                "PASS: Talos accepted the configuration. Watch the console for installation."
            )
    except bootstrap.PreflightError as exc:
        print(f"Backup preflight failed: {exc}", file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        print(
            f"Backup operation failed during {stage}.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
