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

import backup_talos_install as install  # noqa: E402
from homelab import smoke  # noqa: E402
from homelab.talos import bootstrap, config, credentials  # noqa: E402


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
    parser.add_argument("--talosctl", type=Path, required=True)
    parser.add_argument("--unwrap", type=Path, required=True)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        bootstrap.harden()
        bootstrap.require_private_repository(root=install.ROOT, record=install.RECORD)
        talosctl = bootstrap.executable(args.talosctl, "talosctl")
        unwrap = bootstrap.executable(args.unwrap, "homelab-unwrap")
        with credentials.ram_directory(args.ram_root):
            pass
        client = install.issue_client(
            talosctl, install.recover_identity(unwrap), args.ram_root
        )
        with config.memory_file(client) as fd:
            session = BackupTalos(
                [
                    talosctl,
                    "--talosconfig",
                    f"/proc/self/fd/{fd}",
                    "--endpoints",
                    install.NODE,
                    "--nodes",
                    install.NODE,
                ],
                fd,
            )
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
