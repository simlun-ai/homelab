"""Upgrade a registered homelab Talos node with a digest-pinned installer."""

import argparse
import base64
import fcntl
import ipaddress
import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from uuid import UUID

import yaml

COMMON = Path(__file__).resolve().parent
ROOT = COMMON.parents[1]
sys.path[:0] = [str(COMMON), str(ROOT / "scripts")]
import pi_efi  # noqa: E402
import schematic  # noqa: E402

from homelab.talos import (  # noqa: E402
    authority,
    bootstrap,
    config,
    credentials,
    install_release,
    maintenance,
)

# Vendor namespace defined by the systemd Boot Loader Interface.
# https://systemd.io/BOOT_LOADER_INTERFACE/
SYSTEMD_BOOT_EFI_GUID = "4a67b082-0a4c-41cf-b6c7-440b29bb8c4f"
SCHEMATIC_TYPE = "ImageFactorySchematics.runtime.talos.dev"
BOOT_ID = "/proc/sys/kernel/random/boot_id"
BOOT_TIMEOUT = 300


@dataclass(frozen=True)
class Node:
    address: str
    uuid: str
    schematic: Path
    role: str
    required_extensions: tuple[str, ...] = ()


def string(value: object, key: str) -> str:
    result = authority.field(value, key)
    if not isinstance(result, str) or not result:
        raise ValueError(f"Expected a nonempty {key}")
    return result


def profile(scope: Path) -> list[Node]:
    value: object = yaml.safe_load((scope / "talos/upgrade.yaml").read_text())
    rows = authority.field(value, "nodes")
    if not isinstance(rows, list) or not rows:
        raise ValueError("The upgrade profile must list the installed nodes")
    nodes: list[Node] = []
    for node_config in cast(list[object], rows):
        if not isinstance(node_config, dict):
            raise ValueError("Expected an upgrade node mapping")
        row = cast(dict[str, object], node_config)
        extensions = row.get("required_extensions", [])
        if not isinstance(extensions, list) or not all(
            isinstance(name, str) and name for name in cast(list[object], extensions)
        ):
            raise ValueError("Expected a list of required Talos extension names")
        node = Node(
            str(ipaddress.ip_address(string(row, "address"))),
            str(UUID(string(row, "uuid"))),
            (scope / "talos" / string(row, "schematic")).resolve(),
            string(row, "role"),
            tuple(cast(list[str], extensions)),
        )
        if (
            not node.schematic.is_relative_to(scope / "talos")
            or not node.schematic.is_file()
        ):
            raise ValueError("Invalid schematic path in the upgrade profile")
        if node.role not in ("controlplane", "worker"):
            raise ValueError("Expected a controlplane or worker role")
        nodes.append(node)
    if len({n.address for n in nodes}) != len(nodes) or len(
        {n.uuid for n in nodes}
    ) != len(nodes):
        raise ValueError("Upgrade nodes must have distinct addresses and UUIDs")
    if not any(n.role == "controlplane" for n in nodes):
        raise ValueError("The upgrade profile must include the control plane")
    return sorted(nodes, key=lambda node: node.role)


def release_number(value: str) -> tuple[int, int, int]:
    match = install_release.RELEASE.fullmatch(value)
    if match is None:
        raise ValueError("Use a stable Talos version of the form vX.Y.Z")
    return int(match[1]), int(match[2]), int(match[3])


@dataclass(frozen=True)
class Talos:
    command: list[str]
    fd: int

    def run(self, *args: str, timeout: float = 60) -> None:
        subprocess.run(
            [*self.command, *args], pass_fds=(self.fd,), check=True, timeout=timeout
        )

    def read(self, *args: str, timeout: float = 20) -> bytes:
        return subprocess.check_output(
            [*self.command, *args], pass_fds=(self.fd,), timeout=timeout
        )

    def spec(self, resource: str, *names: str) -> object:
        result: object = yaml.safe_load(
            self.read("get", resource, *names, "-o", "yaml")
        )
        return authority.field(result, "spec")

    def efi(self, name: str, *, optional: bool = False) -> str:
        path = f"/sys/firmware/efi/efivars/{name}-{SYSTEMD_BOOT_EFI_GUID}"
        result = subprocess.run(
            [*self.command, "read", path],
            pass_fds=(self.fd,),
            capture_output=True,
            timeout=20,
        )
        if optional and result.returncode and b"code = NotFound" in result.stderr:
            return ""
        result.check_returncode()
        return result.stdout[4:].decode("utf-16-le").rstrip("\0")

    def version(self) -> str:
        _, separator, server = self.read("version").decode().partition("Server:")
        match = re.search(r"^\s*Tag:\s+(\S+)\s*$", server, re.M)
        if not separator or match is None:
            raise ValueError("Cannot determine the running Talos version")
        return match[1]

    def schematic_id(self) -> str:
        return string(
            self.spec(SCHEMATIC_TYPE, "image-factory-schematic"), "schematicId"
        )

    def check_extensions(self, required: tuple[str, ...]) -> None:
        if not required:
            return
        rows: list[object] = list(
            yaml.safe_load_all(self.read("get", "extensions", "-o", "yaml"))
        )
        installed = {
            string(authority.field(authority.field(row, "spec"), "metadata"), "name")
            for row in rows
            if row is not None
        }
        missing = sorted(set(required) - installed)
        if missing:
            raise ValueError(f"Missing Talos extensions: {', '.join(missing)}")

    def check_node(self, node: Node) -> None:
        self.check_node_identity(node.uuid)
        self.check_system_mirror()
        if not self.encrypted_volumes_ready():
            raise ValueError("STATE and EPHEMERAL must be ready with LUKS2")

    def check_node_identity(self, uuid: str) -> None:
        if str(UUID(string(self.spec("systeminformation"), "uuid"))) != uuid:
            raise ValueError(
                "The responding node UUID differs from the upgrade profile"
            )

    def check_system_mirror(self) -> None:
        disk = self.spec("SystemDisks.block.talos.dev", "system-disk")
        device = string(disk, "diskID")
        if not pi_efi.MD_DEVICE.fullmatch(device):
            raise ValueError("The Talos system disk is not an MD device")
        for attribute, expected in pi_efi.RAID1_HEALTH:
            value = self.read("read", f"/sys/class/block/{device}/md/{attribute}")
            if value.decode().strip() != expected:
                raise ValueError(
                    f"The OS RAID1 mirror {device} must be healthy and idle "
                    f"({attribute} must be {expected})"
                )

    def encrypted_volume_ready(self, name: str) -> bool:
        volume = self.spec("volumestatus", name)
        if string(volume, "phase") != "ready":
            return False
        if string(volume, "encryptionProvider") != "luks2":
            raise ValueError(f"{name} must use LUKS2")
        return True

    def encrypted_volumes_ready(self) -> bool:
        return all(self.encrypted_volume_ready(name) for name in ("STATE", "EPHEMERAL"))


def debug_efi(
    talos: Talos, image: str, partuuid: str, running: str, target: str = ""
) -> None:
    # The existing debug API supplies /host and a private mount namespace.
    encoded = base64.b64encode((COMMON / "pi_efi.py").read_bytes()).decode("ascii")
    program = f"exec(__import__('base64').b64decode('{encoded}'))"
    arguments = ["/usr/local/bin/python3", "-I", "-B", "-c", program, partuuid, running]
    if target:
        arguments.append(target)
    with subprocess.Popen(
        [*talos.command, "debug", image, "--args", ",".join(arguments)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        pass_fds=(talos.fd,),
    ) as process:
        # Keep the input pipe open until exit, as EOF cancels the debug stream.
        try:
            if process.wait(timeout=180):
                raise RuntimeError("EFI diagnostic container failed")
            assert process.stdout is not None
            output = process.stdout.read().decode()
        finally:
            if process.poll() is None:
                process.kill()
    print(output.strip(), flush=True)
    if (pi_efi.WRITTEN if target else pi_efi.CHECKED) not in output.splitlines():
        raise RuntimeError("EFI operation did not return its verification report")


def ensure_trust_kms(scope: Path) -> None:
    def status() -> dict[str, object]:
        data: object = json.loads(
            subprocess.check_output(
                [
                    "make",
                    "--no-print-directory",
                    "-s",
                    "-C",
                    str(scope),
                    "kms-window-status",
                ],
                timeout=60,
            )
        )
        if not isinstance(data, dict):
            raise ValueError("Expected Trust KMS window status")
        return cast(dict[str, object], data)

    window = status()
    if window.get("state") == "locked":
        subprocess.run(
            ["make", "--no-print-directory", "-C", str(scope), "kms-window-open"],
            check=True,
            timeout=240,
        )
        window = status()
    remaining = window.get("remaining")
    if (
        window.get("state") != "active"
        or not isinstance(remaining, (int, float))
        or remaining < BOOT_TIMEOUT
    ):
        raise ValueError("Open a fresh Trust KMS window before retrying")


def wait_for_boot(talos: Talos, previous_boot: bytes) -> None:
    deadline = time.monotonic() + BOOT_TIMEOUT
    while time.monotonic() < deadline:
        try:
            if (
                talos.read("read", BOOT_ID, timeout=8) != previous_boot
                and talos.encrypted_volumes_ready()
            ):
                return
        except (subprocess.SubprocessError, OSError):
            pass
        time.sleep(4)
    raise TimeoutError(
        "A fresh Talos boot was not observed. Check the console before retrying."
    )


def upgrade(
    scope: Path,
    node: Node,
    talos: Talos,
    release: str,
    identifier: str,
    *,
    rolling: bool,
    efi_image: str | None,
) -> str:
    talos.check_node(node)
    current = talos.version()
    installed = release_number(current)
    requested = release_number(release)
    if (
        requested < installed
        or requested[0] != installed[0]
        or requested[1] > installed[1] + 1
    ):
        raise ValueError(f"Unsupported upgrade from {current} to {release}")
    arch = "arm64" if efi_image is not None else "amd64"
    if current == release and talos.schematic_id() == identifier:
        talos.check_extensions(node.required_extensions)
        recorded, image = "", ""
        try:
            recorded, image = install_release.read(scope, node.schematic)
        except (OSError, ValueError, KeyError):
            pass
        if recorded != release:
            image = schematic.resolve_installer_image(
                identifier, arch=arch, release=release
            )
        print(
            f"PASS: {node.address} already runs {release} with the expected schematic."
        )
        return image
    previous_boot = talos.read("read", BOOT_ID)
    target = ""
    if efi_image is not None:
        info = re.fullmatch(r"systemd-boot (\d+)[.\w-]*", talos.efi("LoaderInfo"))
        if info is None or int(info[1]) < 260:
            raise ValueError(
                "The Pi EFI workflow requires systemd-boot with on-disk preferred entries"
            )
        running = talos.efi("LoaderEntrySelected")
        partuuid = str(UUID(talos.efi("LoaderDevicePartUUID")))
        if talos.efi("LoaderEntryPreferred", optional=True) or talos.efi(
            "LoaderEntryOneShot", optional=True
        ):
            raise ValueError("Clear the EFI preferred or one-shot entry before staging")
        if talos.efi("LoaderConfigTimeout", optional=True) not in ("menu-hidden", "0"):
            raise ValueError(
                "Set Menu hidden once in systemd-boot before staging a Pi upgrade"
            )
        print("Checking the Pi EFI partition read-only.", flush=True)
        debug_efi(talos, efi_image, partuuid, running)
        image = schematic.resolve_installer_image(
            identifier, arch=arch, release=release
        )
        talos.run(
            "upgrade", "--image", image, "--no-reboot", "--timeout=20m", timeout=1230
        )
        target = talos.efi("LoaderEntryDefault")
        if (
            not pi_efi.UKI.fullmatch(target)
            or not re.fullmatch(
                rf"talos-{re.escape(release)}(?:~[0-9]+)?\.efi", target, re.I
            )
            or target.lower() == running.lower()
        ):
            raise ValueError(
                "Installer did not select a new boot entry for the requested release"
            )
        if scope.name == "trust":
            ensure_trust_kms(scope)
        print(f"Saving {target} as the on-disk boot preference.", flush=True)
        debug_efi(talos, efi_image, partuuid, running, target)
        if rolling:
            talos.run(
                "reboot", "--mode=powercycle", "--drain", "--timeout=20m", timeout=1530
            )
        else:
            talos.run("reboot", "--mode=powercycle", "--wait=false")
    else:
        image = schematic.resolve_installer_image(
            identifier, arch=arch, release=release
        )
        args = [
            "upgrade",
            "--image",
            image,
            "--reboot-mode=powercycle",
            "--timeout=20m",
        ]
        if scope.name == "backup" and not rolling:
            args.append("--drain=false")
        talos.run(*args, timeout=1230)
    print(
        "Verifying the booted version, schematic and encrypted OS mirror.", flush=True
    )
    wait_for_boot(talos, previous_boot)
    talos.check_node(node)
    if talos.version() != release or talos.schematic_id() != identifier:
        raise ValueError("The node returned on an unexpected version or schematic")
    if target and talos.efi("LoaderEntrySelected").lower() != target.lower():
        raise ValueError("The Pi booted an unexpected EFI entry")
    talos.check_extensions(node.required_extensions)
    print(f"PASS: {node.address} booted {release} ({identifier}).")
    return image


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--ram-root", type=Path, required=True)
    parser.add_argument("--unwrap", type=Path, required=True)
    args = parser.parse_args()
    try:
        release_number(args.version)
        scope = args.scope.resolve()
        if scope.parent != ROOT / "clusters" or scope.name not in (
            "trust",
            "backup",
            "pi",
            "metal",
        ):
            raise ValueError("Expected a homelab cluster scope")
        nodes = [(node, schematic.read_id(node.schematic)) for node in profile(scope)]
        efi_image = (
            maintenance.python_image(scope) if scope.name in ("trust", "pi") else None
        )
        controlplane = [
            node.address for node, _ in nodes if node.role == "controlplane"
        ]
        workers = [node.address for node, _ in nodes if node.role == "worker"]
        rolling = len(nodes) > 1
        record = ROOT / f"secrets/wrapped/{scope.name}-talos-bootstrap.json"
        bootstrap.harden()
        signal.signal(signal.SIGTERM, credentials.interrupted)
        signal.signal(signal.SIGHUP, credentials.interrupted)
        bootstrap.require_private_repository(root=ROOT, record=record)
        talosctl = bootstrap.executable(scope / "bin/talosctl", "talosctl")
        unwrap = bootstrap.executable(args.unwrap, "homelab-unwrap")
        with credentials.ram_directory(args.ram_root):
            pass
        lock = os.open(
            args.ram_root / f"homelab-talos-upgrade-{scope.name}.lock",
            os.O_CREAT | os.O_NOFOLLOW | os.O_RDONLY,
            0o600,
        )
        with os.fdopen(lock):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            print(
                f"Touch the YubiKey to recover the {scope.name} Talos identity.",
                flush=True,
            )
            with bootstrap.hsm_progress_terminal() as terminal:
                bundle = bootstrap.recover_bundle(
                    unwrap,
                    record=record,
                    key_id=f"homelab/v1/{scope.name}/talos/bootstrap/r1",
                    stderr=terminal,
                )
            ca, key = authority.talos_ca(bundle)
            client = credentials.issue(
                talosctl,
                ca,
                key,
                args.ram_root,
                context=scope.name,
                node=controlplane[0],
            )
            health_args = [
                "health",
                "--wait-timeout=5m",
                "--control-plane-nodes",
                ",".join(controlplane),
            ]
            if workers:
                health_args.extend(("--worker-nodes", ",".join(workers)))
            with config.memory_file(client) as fd:
                command = [talosctl, "--talosconfig", f"/proc/self/fd/{fd}"]
                health = Talos(
                    [
                        *command,
                        "--endpoints",
                        ",".join(controlplane),
                        "--nodes",
                        ",".join(controlplane),
                    ],
                    fd,
                )
                if rolling:
                    health.run(*health_args, timeout=330)
                images: dict[str, str] = {}
                for node, identifier in nodes:
                    talos = Talos(
                        [
                            *command,
                            "--endpoints",
                            node.address,
                            "--nodes",
                            node.address,
                        ],
                        fd,
                    )
                    print(f"Checking {node.address} before upgrade.", flush=True)
                    image = upgrade(
                        scope,
                        node,
                        talos,
                        args.version,
                        identifier,
                        rolling=rolling,
                        efi_image=efi_image,
                    )
                    if identifier in images and images[identifier] != image:
                        raise ValueError(
                            "The installer digest changed during the rollout"
                        )
                    images[identifier] = image
                    if rolling:
                        health.run(*health_args, timeout=330)
            path = install_release.write(scope, args.version, images)
            print(f"Verified reinstall release recorded in {path.relative_to(ROOT)}.")
    except (
        ValueError,
        KeyError,
        yaml.YAMLError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ) as error:
        # The detailed credentials subprocess errors can contain private material.
        message = (
            str(error)
            if type(error) is ValueError or isinstance(error, bootstrap.PreflightError)
            else ""
        )
        print(
            f"Talos upgrade stopped. {message} Check the last stage and the node before retrying.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
