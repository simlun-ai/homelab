"""Run read-only smoke checks for the running Trust installation."""

import argparse
import subprocess
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import TracebackType

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cluster_services import ClusterServices  # noqa: E402
from lan_endpoints import LanEndpoints  # noqa: E402
from openbao_backups import OpenBaoBackups  # noqa: E402
from smoke_support import TrustCase, TrustSession  # noqa: E402
from talos_and_kubernetes import TalosAndKubernetes  # noqa: E402

ErrorInfo = (
    tuple[type[BaseException], BaseException, TracebackType] | tuple[None, None, None]
)


class SmokeResult(unittest.TestResult):
    def report(self, status: str, test: unittest.TestCase, detail: str = "") -> None:
        group, method = test.id().rsplit(".", 2)[-2:]
        name = method.removeprefix("test_").replace("_", " ")
        suffix = f" ({detail})" if detail else ""
        print(f"{status}  {group} / {name}{suffix}", flush=True)

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self.report("PASS", test, test.detail if isinstance(test, TrustCase) else "")

    def addFailure(self, test: unittest.TestCase, err: ErrorInfo) -> None:
        super().addFailure(test, err)
        self.report("FAIL", test, str(err[1]))

    def addError(self, test: unittest.TestCase, err: ErrorInfo) -> None:
        super().addError(test, err)
        # Native responses and credential recovery errors may contain private data.
        self.report(
            "FAIL", test, f"Could not complete the check ({type(err[1]).__name__})"
        )


def run_checks(session: TrustSession) -> SmokeResult:
    checks = unittest.TestSuite(
        group(name, session)
        for group in (TalosAndKubernetes, ClusterServices, LanEndpoints, OpenBaoBackups)
        for name in unittest.defaultTestLoader.getTestCaseNames(group)
    )
    result = SmokeResult()
    checks.run(result)
    return result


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
    passed = result.testsRun - len(result.failures) - len(result.errors)
    print(f"{passed}/{result.testsRun} checks passed")
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())
