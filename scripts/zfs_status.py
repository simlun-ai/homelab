"""Run the read-only OpenZFS report on a registered Talos cluster."""

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "clusters/common")]
from upgrade import Talos, profile  # noqa: E402

import cluster_clients  # noqa: E402
import zfs_status_host as report  # noqa: E402
from homelab.talos import bootstrap, config, maintenance  # noqa: E402


def show_report(session: Talos, scope: Path) -> int:
    try:
        output = maintenance.debug_python(
            session.command,
            session.fd,
            maintenance.python_image(scope),
            Path(report.__file__),
            scope.name,
            namespace="cri",
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        if exc.output:
            print(exc.output.decode(errors="replace"), end="", flush=True)
        print("The ZFS inspection did not complete successfully.", file=sys.stderr)
        return 1
    lines = output.decode(errors="replace").splitlines()
    if not lines or lines[-1] != report.COMPLETE:
        print("\n".join(lines), flush=True)
        print("The ZFS inspection did not return a complete report.", file=sys.stderr)
        return 1
    print("\n".join(lines[:-1]), flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=cluster_clients.PROFILES, required=True)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    scope = ROOT / "clusters" / str(args.scope)
    stage = "cluster profile and workstation tools"
    try:
        bootstrap.harden()
        (node,) = profile(scope)
        if node.address != cluster_clients.profile_for(scope.name).node:
            raise bootstrap.PreflightError("ZFS node differs from the client profile")
        stage = "Talos admin client acquisition"
        client = cluster_clients.get_talos_client(scope.name, args.ram_root)
        stage = "authenticated node verification and ZFS inspection"
        with config.memory_file(client) as fd:
            session = Talos(cluster_clients.talos_command(scope.name, fd), fd)
            session.check_node_identity(node.uuid)
            return show_report(session, scope)
    except bootstrap.PreflightError as exc:
        print(f"ZFS inspection preflight failed. {exc}", file=sys.stderr)
    except (
        OSError,
        KeyError,
        ValueError,
        RuntimeError,
        yaml.YAMLError,
        subprocess.SubprocessError,
    ):
        print(f"ZFS inspection failed during {stage}.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
