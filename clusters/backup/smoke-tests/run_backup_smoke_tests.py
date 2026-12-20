"""Run read-only smoke checks for the running Backup installation."""

import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE),
    str(HERE.parents[2] / "scripts"),
    str(HERE.parents[1] / "common"),
]
from backup_kubernetes_checks import BackupInfrastructure, BackupWorkloads  # noqa: E402
from backup_session import BackupSession  # noqa: E402
from backup_storage_checks import BackupStorage  # noqa: E402
from backup_talos_checks import BackupTalosNode  # noqa: E402

import cluster_clients  # noqa: E402
from homelab import smoke  # noqa: E402
from homelab.talos import bootstrap, config  # noqa: E402


def run_checks(session: BackupSession, suite: str = "all") -> smoke.SmokeResult:
    return smoke.run_checks(
        session,
        suite,
        infrastructure=(BackupTalosNode, BackupStorage, BackupInfrastructure),
        workload=(BackupWorkloads,),
    )


def main() -> int:
    args = smoke.parse_args(__doc__)
    try:
        bootstrap.harden()
        client = cluster_clients.get_talos_client("backup", args.ram_root)
        with config.memory_file(client) as fd, ExitStack() as stack:
            session = BackupSession(
                cluster_clients.talos_command("backup", fd), fd, stack
            )
            result = run_checks(session, args.suite)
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
