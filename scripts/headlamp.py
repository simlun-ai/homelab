"""Issue a short-lived Headlamp viewer token for the selected cluster."""

import argparse
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_clients
from homelab.talos import bootstrap, config


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True, choices=cluster_clients.PROFILES)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        bootstrap.require_pipe()
        bootstrap.harden()
        kubectl = bootstrap.executable(
            cluster_clients.CLUSTERS / args.scope / "bin/kubectl", "kubectl"
        )
        with redirect_stdout(sys.stderr):
            kubeconfig = cluster_clients.get_kubeconfig(args.scope, args.ram_root)
        with config.memory_file(kubeconfig) as fd:
            token = bootstrap.capture_bundle(
                [
                    kubectl,
                    "--kubeconfig",
                    f"/proc/self/fd/{fd}",
                    "-n",
                    "headlamp",
                    "create",
                    "token",
                    "headlamp-viewer",
                    "--duration=1h",
                ],
                timeout=30,
                pass_fds=(fd,),
            )
        sys.stdout.buffer.write(token)
        sys.stdout.buffer.flush()
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ):
        print(
            "Headlamp login token issuance stopped. Use a pipe to your clipboard.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
