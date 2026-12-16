"""Acquire scoped Talos and Kubernetes clients and run the cluster's pinned kubectl."""

import argparse
import os
import shlex
import subprocess
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_identity as backup
import trust_talos_config as trust
from homelab.talos import authority, bootstrap, config, credentials, session

ROOT = Path(__file__).resolve().parents[1]
CLUSTERS = ROOT / "clusters"


@dataclass(frozen=True)
class ClientProfile:
    node: str
    endpoint: str
    record: Path
    key_id: str
    verify_node: Callable[[list[str], int], None] | None = None


PROFILES = {
    "backup": ClientProfile(
        backup.NODE,
        backup.ENDPOINT,
        backup.RECORD,
        backup.KEY_ID,
        backup.verify_backup_node,
    ),
    "trust": ClientProfile(
        trust.INSTALL_NODE,
        trust.INSTALL_ENDPOINT,
        trust.secrets.RECORD,
        trust.secrets.KEY_ID,
    ),
}


def profile_for(cluster: str) -> ClientProfile:
    if cluster not in PROFILES:
        raise bootstrap.PreflightError(f"No client profile for {cluster}")
    return PROFILES[cluster]


def _issue_talos_client(cluster: str, profile: ClientProfile, ram_root: Path) -> bytes:
    """Recover the registered authority once and return only the issued client."""
    bootstrap.require_private_repository(root=ROOT, record=profile.record)
    talosctl = bootstrap.executable(CLUSTERS / cluster / "bin/talosctl", "talosctl")
    unwrap = bootstrap.executable(
        Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
    )
    with credentials.ram_directory(ram_root):
        pass
    print(
        f"Touch the YubiKey to recover the {cluster.title()} Talos identity.",
        flush=True,
    )
    with bootstrap.hsm_progress_terminal() as terminal:
        bundle = bootstrap.recover_bundle(
            unwrap, record=profile.record, key_id=profile.key_id, stderr=terminal
        )
    ca, key = authority.talos_ca(bundle)
    return credentials.issue(
        talosctl, ca, key, ram_root, context=cluster, node=profile.node
    )


def get_talos_client(cluster: str, ram_root: Path) -> bytes:
    profile = profile_for(cluster)
    active = session.resolve(cluster, ram_root, profile.node, profile.endpoint)
    if active is not None:
        return active.talosconfig
    return _issue_talos_client(cluster, profile, ram_root)


def talos_command(cluster: str, fd: int) -> list[str]:
    node = profile_for(cluster).node
    return [
        bootstrap.executable(CLUSTERS / cluster / "bin/talosctl", "talosctl"),
        "--talosconfig",
        f"/proc/self/fd/{fd}",
        "--endpoints",
        node,
        "--nodes",
        node,
    ]


def kubeconfig_from_talos_client(cluster: str, fd: int) -> bytes:
    """Fetch a fresh kubeconfig using the caller's existing Talos descriptor."""
    command = talos_command(cluster, fd)
    verify = profile_for(cluster).verify_node
    if verify is not None:
        verify(command, fd)
    return config.kubernetes_client(command, fd)


def get_kubeconfig(
    cluster: str, ram_root: Path, *, recheck_node: bool = False
) -> bytes:
    profile = profile_for(cluster)
    active = session.resolve(cluster, ram_root, profile.node, profile.endpoint)
    if active is not None:
        # Key delivery requires a live hardware check even on session reuse.
        if recheck_node and profile.verify_node:
            with config.memory_file(active.talosconfig) as fd:
                profile.verify_node(talos_command(cluster, fd), fd)
        return active.kubeconfig
    with config.memory_file(_issue_talos_client(cluster, profile, ram_root)) as fd:
        return kubeconfig_from_talos_client(cluster, fd)


def kubectl(cluster: str, ram_root: Path, arguments: str) -> int:
    argv = shlex.split(arguments)
    if not argv:
        raise bootstrap.PreflightError("Set KUBECTL_ARGS, for example 'get nodes'")
    binary = bootstrap.executable(CLUSTERS / cluster / "bin/kubectl", "kubectl")
    with redirect_stdout(sys.stderr):
        kubeconfig = get_kubeconfig(cluster, ram_root)
    with config.memory_file(kubeconfig) as fd:
        return subprocess.run(
            [binary, "--kubeconfig", f"/proc/self/fd/{fd}", *argv],
            pass_fds=(fd,),
            check=False,
        ).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True, choices=PROFILES)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        bootstrap.harden()
        os.umask(0o077)
        return kubectl(args.scope, args.ram_root, os.environ.get("KUBECTL_ARGS", ""))
    except bootstrap.PreflightError as exc:
        print(f"kubectl preflight failed: {exc}", file=sys.stderr)
    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ):
        print(f"Could not run kubectl for {args.scope}.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
