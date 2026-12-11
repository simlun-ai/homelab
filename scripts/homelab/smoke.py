"""Run named read-only smoke checks and report safe results."""

import unittest
from types import TracebackType


class SmokeCase[Session](unittest.TestCase):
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
    session: Session, *groups: type[SmokeCase[Session]]
) -> SmokeResult:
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
