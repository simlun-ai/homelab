"""Run read-only smoke checks for the running Backup installation."""

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE),
    str(HERE.parents[2] / "scripts"),
    str(HERE.parents[1] / "common"),
]
from backup_kubernetes_checks import BackupKubernetes  # noqa: E402
from backup_storage_checks import BackupStorage  # noqa: E402
from backup_talos_checks import BackupTalosNode  # noqa: E402
from upgrade import Talos  # noqa: E402

import cluster_clients  # noqa: E402
from homelab import smoke  # noqa: E402
from homelab.talos import bootstrap, config  # noqa: E402


class BackupTalos(Talos):
    def read(self, *args: str, timeout: float = 10) -> bytes:
        try:
            return bootstrap.capture_bundle(
                [*self.command, *args], timeout=timeout, pass_fds=(self.fd,)
            )
        except (OSError, RuntimeError, ValueError):
            raise AssertionError("Backup Talos query failed or timed out") from None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        bootstrap.harden()
        client = cluster_clients.get_talos_client("backup", args.ram_root)
        with config.memory_file(client) as fd:
            session = BackupTalos(cluster_clients.talos_command("backup", fd), fd)
            result = smoke.run_checks(
                session, BackupTalosNode, BackupStorage, BackupKubernetes
            )
    except bootstrap.PreflightError as exc:
        print(f"Backup smoke-test preflight failed: {exc}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        print(
            "Backup client setup failed. Check the wrapped records and YubiKey.",
            file=sys.stderr,
        )
        return 1
    return smoke.exit_status(result)


if __name__ == "__main__":
    sys.exit(main())
