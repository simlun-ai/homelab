"""Run read-only smoke checks for the running Trust installation."""

import argparse
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cluster_services import ClusterServices  # noqa: E402
from lan_endpoints import LanEndpoints  # noqa: E402
from openbao_backups import OpenBaoBackups  # noqa: E402
from smoke_support import TrustSession  # noqa: E402
from talos_and_kubernetes import TalosAndKubernetes  # noqa: E402
from zfs_pool import ZfsPool  # noqa: E402

from homelab import smoke  # noqa: E402


def run_checks(session: TrustSession) -> smoke.SmokeResult:
    return smoke.run_checks(
        session,
        TalosAndKubernetes,
        ClusterServices,
        ZfsPool,
        LanEndpoints,
        OpenBaoBackups,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    session = TrustSession()
    with ExitStack() as stack:
        try:
            session.connect(stack, args.ram_root)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            print(
                "Trust client setup failed. Check the wrapped records, YubiKey, and Talos connection.",
                file=sys.stderr,
            )
        result = run_checks(session)
    return smoke.exit_status(result)


if __name__ == "__main__":
    sys.exit(main())
