"""Use a fresh Trust admin client without persisting credentials."""

import argparse
import ipaddress
import json
import signal
import subprocess
import sys
from pathlib import Path
from typing import cast

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_talos_recovery as recovery

credentials = recovery.credentials
config = recovery.config
secrets = recovery.secrets
CONTEXT = "trust"


def node_address() -> str:
    """Use the committed public node address instead of a second IP inventory."""
    documents: list[object] = list(
        yaml.safe_load_all(
            (config.SCOPE / "talos/rendered/trust-cp1.yaml").read_bytes()
        )
    )
    addresses: list[str] = []
    for value in documents:
        if not isinstance(value, dict):
            continue
        doc = cast(dict[str, object], value)
        if doc.get("kind") != "LinkConfig":
            continue
        entries = doc.get("addresses")
        if not isinstance(entries, list):
            raise ValueError("Expected public node addresses")
        for entry in cast(list[object], entries):
            address = recovery.field(entry, "address")
            if not isinstance(address, str):
                raise ValueError("Expected a node address")
            interface = ipaddress.ip_interface(address)
            if interface.version == 4:
                addresses.append(str(interface.ip))
    if len(addresses) != 1:
        raise ValueError("Expected one unambiguous Trust IPv4 node address")
    return addresses[0]


def inspect(
    talosctl: str,
    unwrap_cli: str,
    root: Path,
    *,
    repo: Path | None = None,
    record: Path | None = None,
    key_id: str = secrets.KEY_ID,
) -> dict[str, object]:
    record = secrets.RECORD if record is None else record
    secrets.require_private_repository(root=repo, record=record)
    # Reject missing records and unusable RAM before asking for YubiKey touch.
    if not record.is_file() or record.is_symlink():
        raise secrets.PreflightError("Existing wrapped bootstrap record is required")
    node = node_address()
    with credentials.ram_directory(root):
        pass
    print(
        "Touch the YubiKey when it flashes to recover the existing authority.",
        flush=True,
    )
    with secrets.hsm_progress_terminal() as terminal:
        bundle = secrets.recover_bundle(
            unwrap_cli, record=record, key_id=key_id, stderr=terminal
        )
    ca, key = recovery.talos_ca(bundle)
    client = credentials.issue(talosctl, ca, key, root, context=CONTEXT, node=node)
    info = config.validate_client(talosctl, client, CONTEXT)
    if info.get("endpoints") != [node] or info.get("nodes") != [node]:
        raise ValueError("Unexpected Talos administration target")
    # Never print the raw config or arbitrary native output. Only public metadata.
    public = {
        name: info[name]
        for name in (
            "context",
            "endpoints",
            "nodes",
            "roles",
            "certNotBefore",
            "certNotAfter",
        )
        if name in info
    }
    print(json.dumps(public, indent=2), flush=True)
    print("PASS: 24-hour client inspected locally; protected workspaces removed.")
    return public


def run_on_node(
    talosctl: str, unwrap_cli: str, root: Path, arguments: list[str]
) -> None:
    secrets.require_private_repository()
    node = node_address()
    with secrets.hsm_progress_terminal() as terminal:
        bundle = secrets.recover_bundle(
            unwrap_cli, record=secrets.RECORD, key_id=secrets.KEY_ID, stderr=terminal
        )
    ca, key = recovery.talos_ca(bundle)
    client = credentials.issue(talosctl, ca, key, root, context=CONTEXT, node=node)
    with config.memory_file(client) as fd:
        subprocess.run(
            [
                talosctl,
                *arguments,
                "--talosconfig",
                f"/proc/self/fd/{fd}",
                "--endpoints",
                node,
                "--nodes",
                node,
            ],
            pass_fds=(fd,),
            check=True,
            timeout=60,
        )


def configure_workload_scheduling(
    talosctl: str, unwrap_cli: str, root: Path, *, dry_run: bool
) -> None:
    patch = config.SCOPE / "talos/patches/nodes/trust-cp1/workload-scheduling.yaml"
    arguments = ["patch", "machineconfig", "--mode=no-reboot", "--patch", f"@{patch}"]
    if dry_run:
        arguments.append("--dry-run")
    run_on_node(talosctl, unwrap_cli, root, arguments)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "inspect",
            "bootstrap",
            "reboot",
            "shutdown",
            "scheduling-preview",
            "scheduling-apply",
        ),
    )
    parser.add_argument("--talosctl", type=Path, required=True)
    parser.add_argument("--unwrap", type=Path, required=True)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        secrets.harden()
        signal.signal(signal.SIGTERM, credentials.interrupted)
        signal.signal(signal.SIGHUP, credentials.interrupted)
        talosctl = secrets.executable(args.talosctl, "talosctl")
        unwrap = secrets.executable(args.unwrap, "homelab-unwrap")
        if args.action == "inspect":
            inspect(talosctl, unwrap, args.ram_root)
        elif args.action == "bootstrap":
            run_on_node(talosctl, unwrap, args.ram_root, ["bootstrap"])
            print("PASS: Talos accepted the bootstrap request for trust-cp1.")
        elif args.action in ("reboot", "shutdown"):
            reboot_args = ["--mode=powercycle"] if args.action == "reboot" else []
            run_on_node(
                talosctl,
                unwrap,
                args.ram_root,
                [args.action, *reboot_args, "--wait=false"],
            )
            print(f"PASS: Talos accepted the {args.action} request for trust-cp1.")
        else:
            configure_workload_scheduling(
                talosctl,
                unwrap,
                args.ram_root,
                dry_run=args.action == "scheduling-preview",
            )
    except secrets.PreflightError as exc:
        print(f"Administration preflight failed: {exc}", file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        print(
            "Administration failed; details suppressed. See the last stage above.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
