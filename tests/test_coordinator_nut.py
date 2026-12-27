"""Exercise the coordinator NUT checks without SSH, USB or shutdown commands."""

import importlib.util
import subprocess
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

UPS = Path(__file__).resolve().parents[1] / "support/ups"
SCRIPT = UPS / "ansible/roles/coordinator_nut/files/verify_nut.py"
spec = importlib.util.spec_from_file_location("verify_nut", SCRIPT)
assert spec is not None and spec.loader is not None
nut = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nut)

LISTENER = 'LISTEN 0 16 127.0.0.1:3493 0.0.0.0:* users:(("upsd",pid=100,fd=3))'
SAMPLE = "driver.name: usbhid-ups\nups.status: OL\nups.load: 36\nups.serial: private"


class NutTests(unittest.TestCase):
    def test_make_restricts_both_playbooks_to_aux(self) -> None:
        for target in ("nut-install", "verify-nut"):
            for host in ("ups-aux", "ups-pi", "ups-metal", "", "all"):
                with self.subTest(target=target, host=host):
                    result = subprocess.run(
                        [
                            "make",
                            "-s",
                            "-o",
                            "check-tools",
                            "-o",
                            "ssh-key-check",
                            "ANSIBLE_PLAYBOOK=/bin/echo",
                            target,
                            f"HOST={host}",
                        ],
                        cwd=UPS,
                        capture_output=True,
                        text=True,
                    )
                    if host == "ups-aux":
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn("--limit ups-aux", result.stdout)
                        self.assertIn(f"/{target}.yaml", result.stdout)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertNotIn("--limit", result.stdout)

    def test_only_one_local_listener(self) -> None:
        nut.check_listener(LISTENER)
        for address in ("0.0.0.0:3493", "[::]:3493", "127.0.0.1:1234"):
            other = LISTENER.replace("127.0.0.1:3493", address)
            with self.assertRaises(SystemExit):
                nut.check_listener(f"{LISTENER}\n{other}")
        with self.assertRaises(SystemExit):
            nut.check_listener("")

    def test_online_and_on_battery_with_optional_fields_missing(self) -> None:
        for status in ("OL", "OB DISCHRG"):
            with redirect_stdout(StringIO()) as stream:
                nut.report(SAMPLE.replace("OL", status))
            report = stream.getvalue()
            self.assertIn(f"ups.status: {status}", report)
            self.assertIn("ups.load: 36", report)
            self.assertIn("battery.runtime: not reported", report)
            self.assertNotIn("private", report)

    def test_rejects_bad_data_and_power_control(self) -> None:
        for data in (
            SAMPLE.replace("usbhid-ups", "dummy-ups"),
            SAMPLE.replace("ups.status", "unknown"),
            SAMPLE.replace("OL", "WAIT"),
            SAMPLE.replace("OL", "OB FSD"),
            SAMPLE.replace("OL", "OB OL"),
            SAMPLE + "\ndriver.flag.allow_killpower: 1",
        ):
            with self.subTest(data=data), self.assertRaises(SystemExit):
                nut.report(data)

    def test_stale_data_fails(self) -> None:
        stale = subprocess.CompletedProcess(["upsc"], 1, "", "Error: Data stale")
        with (
            patch.object(subprocess, "run", return_value=stale),
            self.assertRaisesRegex(SystemExit, "Data stale"),
        ):
            nut.output("upsc", "aux@127.0.0.1:3493")

    def test_shutdown_guards(self) -> None:
        with TemporaryDirectory() as directory:
            hook = Path(directory) / "nutshutdown"
            hook.touch()
            override = f"root root 644 {hook}"
            with (
                patch.object(
                    nut, "output", side_effect=["masked", "inactive", override]
                ),
                patch.object(subprocess, "run") as process,
            ):
                process.return_value.returncode = 1
                nut.check_shutdown_disabled(hook)
            for mask, state, pgrep, rule, mode in (
                ("disabled", "inactive", 1, override, 0o644),
                ("masked", "active", 1, override, 0o644),
                ("masked", "inactive", 0, override, 0o644),
                ("masked", "inactive", 1, "", 0o644),
                ("masked", "inactive", 1, override, 0o755),
            ):
                hook.chmod(mode)
                with (
                    self.subTest(
                        mask=mask, state=state, pgrep=pgrep, rule=rule, mode=mode
                    ),
                    patch.object(nut, "output", side_effect=[mask, state, rule]),
                    patch.object(subprocess, "run") as process,
                    self.assertRaises(SystemExit),
                ):
                    process.return_value.returncode = pgrep
                    nut.check_shutdown_disabled(hook)
