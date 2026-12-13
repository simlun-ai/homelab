"""Recover Trust credentials for Talos, Kubernetes and cert-manager."""

import re
import sys
from pathlib import Path

import trust_talos_recovery as recovery
from homelab.talos import config as talos_config

ROOT = recovery.secrets.ROOT
SCOPE = ROOT / "clusters/trust"
NODE = "10.10.0.10"
CLOUDFLARE_RECORD = ROOT / "secrets/wrapped/trust-cert-manager-cloudflare.json"
CLOUDFLARE_KEY_ID = "homelab/v1/trust/cert-manager/dns-api/cloudflare/r1"


def recover_cloudflare_token() -> str:
    secrets = recovery.secrets
    unwrap = secrets.executable(
        Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
    )
    print("Touch the YubiKey to recover the Trust cert-manager DNS token.", flush=True)
    with secrets.hsm_progress_terminal() as terminal:
        token = secrets.recover_bundle(
            unwrap, record=CLOUDFLARE_RECORD, key_id=CLOUDFLARE_KEY_ID, stderr=terminal
        )
    if not re.fullmatch(rb"[!-~]{1,512}", token):
        raise recovery.secrets.PreflightError(
            "The wrapped cert-manager record must contain only the Cloudflare token"
        )
    return token.decode("ascii")


def get_talos_client(ram_root: Path) -> bytes:
    secrets = recovery.secrets
    talosctl = secrets.executable(SCOPE / "bin/talosctl", "talosctl")
    unwrap = secrets.executable(
        Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
    )
    secrets.require_private_repository()
    print("Touch the YubiKey to recover the Trust Talos identity.", flush=True)
    with secrets.hsm_progress_terminal() as terminal:
        bundle = secrets.recover_bundle(
            unwrap, record=secrets.RECORD, key_id=secrets.KEY_ID, stderr=terminal
        )
    ca, key = recovery.talos_ca(bundle)
    return recovery.credentials.issue(
        talosctl, ca, key, ram_root, context="trust", node=NODE
    )


def kubeconfig_from_talos_client(fd: int) -> bytes:
    secrets = recovery.secrets
    talosctl = secrets.executable(SCOPE / "bin/talosctl", "talosctl")
    return talos_config.kubernetes_client(
        [
            talosctl,
            "--talosconfig",
            f"/proc/self/fd/{fd}",
            "--endpoints",
            NODE,
            "--nodes",
            NODE,
        ],
        fd,
    )


def get_kubeconfig(ram_root: Path) -> bytes:
    with recovery.config.memory_file(get_talos_client(ram_root)) as fd:
        return kubeconfig_from_talos_client(fd)
