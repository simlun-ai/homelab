"""Run named read-only smoke checks and report safe results."""

import argparse
import unittest
from pathlib import Path
from types import TracebackType
from typing import ClassVar


def parse_args(description: str | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    parser.add_argument(
        "--suite", choices=("all", "infrastructure", "workload"), default="all"
    )
    return parser.parse_args()


class SmokeCase[Session](unittest.TestCase):
    # Keep the original result labels when a group spans both suites.
    report_group: ClassVar[str] = ""

    def __init__(self, method: str, session: Session) -> None:
        super().__init__(method)
        self.session = session
        self.detail = ""


ErrorInfo = (
    tuple[type[BaseException], BaseException, TracebackType] | tuple[None, None, None]
)


class SmokeResult(unittest.TestResult):
    def report(self, status: str, test: unittest.TestCase, detail: str = "") -> None:
        group, method = test.id().rsplit(".", 2)[-2:]
        if isinstance(test, SmokeCase) and test.report_group:
            group = test.report_group
        name = method.removeprefix("test_").replace("_", " ")
        suffix = f" ({detail})" if detail else ""
        print(f"{status}  {group} / {name}{suffix}", flush=True)

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self.report("PASS", test, test.detail if isinstance(test, SmokeCase) else "")

    def addFailure(self, test: unittest.TestCase, err: ErrorInfo) -> None:
        super().addFailure(test, err)
        self.report("FAIL", test, str(err[1]))

    def addError(self, test: unittest.TestCase, err: ErrorInfo) -> None:
        super().addError(test, err)
        # Native responses and credential recovery errors may contain private data.
        self.report(
            "FAIL", test, f"Could not complete the check ({type(err[1]).__name__})"
        )


def run_checks[Session](
    session: Session,
    suite: str,
    *,
    infrastructure: tuple[type[SmokeCase[Session]], ...],
    workload: tuple[type[SmokeCase[Session]], ...],
) -> SmokeResult:
    groups = {
        "all": infrastructure + workload,
        "infrastructure": infrastructure,
        "workload": workload,
    }[suite]
    checks = unittest.TestSuite(
        group(name, session)
        for group in groups
        for name in unittest.defaultTestLoader.getTestCaseNames(group)
    )
    result = SmokeResult()
    checks.run(result)
    return result


def exit_status(result: SmokeResult) -> int:
    passed = result.testsRun - len(result.failures) - len(result.errors)
    print(f"{passed}/{result.testsRun} checks passed")
    return int(not result.wasSuccessful())
