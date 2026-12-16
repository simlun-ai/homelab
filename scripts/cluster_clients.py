"""Select cluster credentials for OpenTofu and run the cluster's pinned kubectl."""

import argparse
import os
import shlex
import subprocess
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_talos_install
import trust_clients
from homelab.talos import bootstrap, config

CLUSTERS = Path(__file__).resolve().parents[1] / "clusters"
LOADERS: dict[str, Callable[[Path], bytes]] = {
    "backup": backup_talos_install.get_kubeconfig,
    "trust": trust_clients.get_kubeconfig,
}


def get_kubeconfig(cluster: str, ram_root: Path) -> bytes:
    if cluster not in LOADERS:
        raise bootstrap.PreflightError(f"No Kubernetes client for {cluster}")
    return LOADERS[cluster](ram_root)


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
    parser.add_argument("--scope", required=True, choices=LOADERS)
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
