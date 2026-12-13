"""Run the read-only OpenZFS report on a registered Talos cluster."""

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "clusters/common")]
from upgrade import Talos, profile  # noqa: E402

import zfs_status_host as report  # noqa: E402
from homelab.talos import authority, bootstrap, config, credentials, maintenance  # noqa: E402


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
    parser.add_argument("--scope", choices=("trust", "backup"), required=True)
    parser.add_argument("--unwrap", type=Path, required=True)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    scope = ROOT / "clusters" / str(args.scope)
    stage = "cluster profile and workstation tools"
    try:
        bootstrap.harden()
        (node,) = profile(scope)
        record = ROOT / "secrets/wrapped" / f"{scope.name}-talos-bootstrap.json"
        bootstrap.require_private_repository(root=ROOT, record=record)
        if not record.is_file() or record.is_symlink():
            raise bootstrap.PreflightError(
                "Existing wrapped Talos identity is required"
            )
        talosctl = bootstrap.executable(scope / "bin/talosctl", "talosctl")
        unwrap = bootstrap.executable(args.unwrap, "homelab-unwrap")
        with credentials.ram_directory(args.ram_root):
            pass
        stage = "Talos identity recovery"
        print(
            f"Touch the YubiKey to recover the {scope.name.title()} Talos identity.",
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
        blob = credentials.issue(
            talosctl, ca, key, args.ram_root, context=scope.name, node=node.address
        )
        stage = "authenticated node verification and ZFS inspection"
        with config.memory_file(blob) as fd:
            session = Talos(
                [
                    talosctl,
                    "--talosconfig",
                    f"/proc/self/fd/{fd}",
                    "--endpoints",
                    node.address,
                    "--nodes",
                    node.address,
                ],
                fd,
            )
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
