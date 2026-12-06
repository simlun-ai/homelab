"""Assemble Trust Talos configurations in memory and optionally install trust-cp1."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

# Explicit local module path, including when launched with Python -I.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_talos_secrets as secrets
from homelab.talos import config as common_config
from homelab.talos import install_release
from homelab.talos.config import (
    memory_file as memory_file,
)
from homelab.talos.config import (
    validate_machine as validate_machine,
)
from homelab.trust_kms import registration

SCOPE = Path(__file__).resolve().parents[1] / "clusters/trust"
CLUSTER = "trust-rehearsal"
ENDPOINT = "https://trust-rehearsal.invalid:6443"
INSTALL_ENDPOINT = "https://trust-api.k8s-aux.lundmark.internal:6443"
INSTALL_NODE = "10.10.0.10"
RAID_PATCH = SCOPE / "talos/trust-cp1-raid1.yaml"
SCHEMATIC = SCOPE / "talos/trust-cp1-zfs.schematic.yaml"


def generate(
    talosctl: str, bundle: bytes, output_type: str, *, install: bool = False
) -> bytes:
    patches = [
        "--config-patch-control-plane",
        "@" + str(SCOPE / "talos/rendered/trust-cp1.yaml"),
    ]
    if install:
        version, image = install_release.read(SCOPE, SCHEMATIC)
        installer = json.dumps(
            {
                "apiVersion": "v1alpha1",
                "kind": "UnattendedInstallConfig",
                "installer": {"image": image},
            }
        )
        patches.extend(
            [
                "--config-patch-control-plane",
                f"@{RAID_PATCH}",
                "--config-patch-control-plane",
                installer,
            ]
        )
    else:
        version = secrets.cluster_version("talos")
    return common_config.generate_machine_config(
        talosctl,
        bundle,
        output_type,
        cluster="trust" if install else CLUSTER,
        endpoint=INSTALL_ENDPOINT if install else ENDPOINT,
        talos_version=version,
        kubernetes_version=secrets.cluster_version("kubernetes"),
        public_args=patches,
    )


def check_install_node(talosctl: str) -> None:
    report = secrets.capture_bundle(
        [
            talosctl,
            "get",
            "systeminformation",
            "--insecure",
            "--nodes",
            INSTALL_NODE,
            "-o",
            "yaml",
        ],
        timeout=20,
    )
    if yaml.safe_load(report)["spec"]["uuid"].lower() != registration.NODE:
        raise secrets.PreflightError(
            "Maintenance node does not match the registered trust-cp1 UUID"
        )


def apply_install(talosctl: str, config: bytes) -> None:
    common_config.apply_install(talosctl, config, node=INSTALL_NODE)


def validate_client(
    talosctl: str, config: bytes, expected_context: str = CLUSTER
) -> dict[str, object]:
    return common_config.validate_client(talosctl, config, expected_context)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--talosctl", type=Path, required=True)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--validate-install", action="store_true")
    actions.add_argument("--apply-install", action="store_true")
    parser.add_argument("--unwrap", type=Path, required=True)
    args = parser.parse_args()
    try:
        secrets.harden()
        talosctl = secrets.executable(args.talosctl, "talosctl")
        unwrap = secrets.executable(args.unwrap, "homelab-unwrap")
        secrets.require_private_repository()
        if args.apply_install:
            print(
                f"Checking trust-cp1 in maintenance mode at {INSTALL_NODE}.",
                flush=True,
            )
            check_install_node(talosctl)
        print(
            "Touch the YubiKey to recover the existing Trust bootstrap identity.",
            flush=True,
        )
        with secrets.hsm_progress_terminal() as terminal:
            bundle = secrets.recover_bundle(
                unwrap, record=secrets.RECORD, key_id=secrets.KEY_ID, stderr=terminal
            )
        print("Validating the full Trust install configuration in memory.", flush=True)
        machine = generate(talosctl, bundle, "controlplane", install=True)
        validate_machine(talosctl, machine)
        print("PASS: full Trust install configuration passed strict metal validation.")
        if args.apply_install:
            print(
                "Sending the install config to trust-cp1; watch the Pi console.",
                flush=True,
            )
            try:
                apply_install(talosctl, machine)
            except (OSError, subprocess.SubprocessError, KeyboardInterrupt):
                print(
                    "Install apply was not acknowledged. Check the Pi console before retrying.",
                    file=sys.stderr,
                )
                return 1
            print(
                "PASS: Talos accepted the install configuration. Check the console for installation progress."
            )

    except secrets.PreflightError as exc:
        print(f"Configuration preflight failed: {exc}", file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        print(
            "Configuration operation failed; details suppressed. See the last stage above.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
