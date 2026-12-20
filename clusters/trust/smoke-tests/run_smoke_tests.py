"""Run read-only smoke checks for the running Trust installation."""

import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cluster_services import InfrastructureServices, WorkloadServices  # noqa: E402
from lan_endpoints import BootstrapKms, WorkloadEndpoints  # noqa: E402
from openbao_backups import OpenBaoBackups  # noqa: E402
from smoke_support import TrustSession  # noqa: E402
from talos_and_kubernetes import TalosAndKubernetes  # noqa: E402
from zfs_pool import ZfsPool  # noqa: E402

from homelab import smoke  # noqa: E402


def run_checks(session: TrustSession, suite: str = "all") -> smoke.SmokeResult:
    return smoke.run_checks(
        session,
        suite,
        infrastructure=(
            TalosAndKubernetes,
            InfrastructureServices,
            ZfsPool,
            BootstrapKms,
        ),
        workload=(WorkloadServices, WorkloadEndpoints, OpenBaoBackups),
    )


def main() -> int:
    args = smoke.parse_args(__doc__)
    session = TrustSession()
    with ExitStack() as stack:
        try:
            session.connect(stack, args.ram_root)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            print(
                "Trust client setup failed. Check the wrapped records, YubiKey, and Talos connection.",
                file=sys.stderr,
            )
        result = run_checks(session, args.suite)
    return smoke.exit_status(result)


if __name__ == "__main__":
    sys.exit(main())
