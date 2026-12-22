"""Issue a one-hour Headlamp viewer or Garage administrator token."""

import argparse
import re
import secrets
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_clients
from homelab.talos import bootstrap, config


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service", required=True, choices=("headlamp", "garage"))
    parser.add_argument("--scope", required=True, choices=cluster_clients.PROFILES)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    garage = args.service == "garage"
    if garage and args.scope != "backup":
        parser.error("Garage is available only on Backup")
    try:
        bootstrap.require_pipe()
        bootstrap.harden()
        kubectl = bootstrap.executable(
            cluster_clients.CLUSTERS / args.scope / "bin/kubectl", "kubectl"
        )
        with redirect_stdout(sys.stderr):
            kubeconfig = cluster_clients.get_kubeconfig(args.scope, args.ram_root)
        if garage:
            name = f"garage-ui-{secrets.token_hex(10)}"
            print(f"One-hour full Garage admin token name: {name}", file=sys.stderr)
            # Garage grants all admin operations when no scope is specified.
            command = [
                "exec",
                "garage-0",
                "--",
                "/garage",
                "admin-token",
                "create",
                "--expires-in",
                "1h",
                "--quiet",
                name,
            ]
        else:
            command = ["create", "token", "headlamp-viewer", "--duration=1h"]
        with config.memory_file(kubeconfig) as fd:
            token = bootstrap.capture_bundle(
                [
                    kubectl,
                    "--kubeconfig",
                    f"/proc/self/fd/{fd}",
                    "-n",
                    args.service,
                    *command,
                ],
                timeout=30,
                pass_fds=(fd,),
            )
        if garage:
            if not re.fullmatch(rb"[0-9a-f]{24}\.[A-Za-z0-9_+/-]{43}\n?", token):
                raise ValueError("Unexpected Garage admin token output")
            token = token.rstrip(b"\n")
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
            f"{args.service.capitalize()} login token issuance stopped. Use a pipe to your clipboard.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
