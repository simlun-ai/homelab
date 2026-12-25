"""Authorization-scoped RAM and service dependencies, with disposable inputs."""

import base64
import fcntl
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import trust_kms_renewal as renewal

FILES = Path(__file__).resolve().parents[1] / "support/ups/ansible/files"


class RenewalTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir="/dev/shm")))
        self.root_path, self.lock_path = renewal.ROOT, renewal.LOCK
        self.mount = root / "ram"
        self.mount.mkdir(mode=0o700)
        self.enterContext(patch.object(renewal, "ROOT", self.mount))
        self.enterContext(patch.object(renewal, "LOCK", root / "renew.lock"))
        self.credential = self.mount / renewal.CREDENTIALS
        self.raw = json.dumps(
            {
                "instance": "authorized",
                "generation": "initial",
                "record": "wrapped-id",
                "state": base64.b64encode(
                    b'{"format":"trust-acme-production-v1"}'
                ).decode(),
                "token": base64.b64encode(b"public-test-token").decode(),
                "email": "test@example.org",
            }
        ).encode()

    def test_workspace_requires_dedicated_mount_noswap_root_and_exclusion(self) -> None:
        with (
            patch.object(Path, "is_mount") as mounted,
            patch.object(renewal.acme, "require_noswap_mount") as require,
            patch.object(renewal.os, "fstat") as info,
        ):
            for uid, mode, exists in (
                (1, 0o700, True),
                (0, 0o750, True),
                (0, 0o700, False),
            ):
                info.return_value = SimpleNamespace(st_uid=uid, st_mode=mode)
                mounted.return_value = exists
                with self.assertRaises(ValueError), renewal.workspace():
                    self.fail()
            info.return_value = SimpleNamespace(st_uid=0, st_mode=0o700)
            mounted.return_value = True
            require.side_effect = ValueError()
            with self.assertRaises(ValueError), renewal.workspace():
                self.fail()
            require.side_effect = None
            with renewal.workspace():
                with self.assertRaises(BlockingIOError), renewal.workspace():
                    self.fail()

    def test_stop_serializes_preflight_and_invalidates_delayed_enrollment(self) -> None:
        def preflight(record: str) -> bytes:
            with (
                renewal.LOCK.open("a") as stop_lock,
                self.assertRaises(BlockingIOError),
            ):
                fcntl.flock(stop_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            raise RuntimeError("End simulated enrollment")

        with (
            patch.object(renewal, "selected", side_effect=preflight) as verify,
            patch.object(renewal, "systemctl") as control,
        ):
            with self.assertRaises(RuntimeError):
                renewal.arm(self.raw)
            renewal.stop()
            self.assertNotEqual(renewal.generation(), "initial")
            with self.assertRaisesRegex(ValueError, "cancelled"):
                renewal.arm(self.raw)
            verify.assert_called_once()
            control.assert_called_once_with(
                "stop", renewal.TIMER, renewal.SERVICE, renewal.MOUNT
            )
            self.assertFalse(self.credential.exists())

    def test_failed_or_stale_enrollment_leaves_no_credentials(self) -> None:
        with (
            patch.object(renewal, "selected"),
            patch.object(renewal.acme, "verify_chain"),
            patch.object(renewal, "fingerprint", return_value="target"),
            patch.object(renewal, "active") as active,
            patch.object(renewal, "systemctl") as control,
            patch.object(Path, "is_mount", side_effect=[False, True] * 3),
            patch.object(
                renewal.os,
                "fstat",
                return_value=SimpleNamespace(st_uid=0, st_mode=0o700),
            ),
            patch.object(renewal.acme, "require_noswap_mount"),
        ):
            active.side_effect = ["target", "target", "other", "target", "target"]
            control.side_effect = ["", RuntimeError(), "", "", "", "", "", ""]
            for error in (RuntimeError, ValueError):
                with self.assertRaises(error):
                    renewal.arm(self.raw)
                self.assertEqual(control.call_args, call("stop", renewal.MOUNT))
                self.assertFalse(self.credential.exists())
                self.assertFalse(renewal.LOCK.with_suffix(".arm").exists())
            renewal.arm(self.raw)
            self.assertEqual(self.credential.read_bytes(), self.raw)
            self.assertEqual(self.credential.stat().st_mode & 0o777, 0o600)
            self.assertEqual(control.call_args, call("start", renewal.TIMER))
            self.assertFalse(renewal.LOCK.with_suffix(".arm").exists())

    def test_status_and_errors_never_print_credentials(self) -> None:
        self.credential.write_bytes(self.raw)
        with patch.object(renewal, "systemctl", return_value="active"):
            status = renewal.status()
            self.assertTrue(status["credentials"])
            self.assertEqual(
                status["production_renewal_paused"],
                renewal.acme.PRODUCTION_RENEWAL_PAUSED,
            )
            self.assertNotIn("token", json.dumps(status))
            self.assertNotIn("example.org", json.dumps(status))
        errors = io.StringIO()
        with (
            patch.object(renewal.sys, "argv", ["renew", "arm"]),
            patch.object(renewal.sys, "stdin", Mock(buffer=io.BytesIO(self.raw))),
            patch.object(renewal.sys, "stderr", errors),
            patch.object(renewal.os, "geteuid", return_value=0),
            patch.object(renewal.os, "umask"),
            patch.object(renewal.resource, "setrlimit"),
            patch.object(
                renewal.acme,
                "require_coordinator_hardening",
                side_effect=ValueError(self.raw),
            ),
            patch.object(renewal, "arm") as arm,
        ):
            self.assertEqual(renewal.main(), 1)
            arm.assert_not_called()
            self.assertNotIn("token", errors.getvalue())

    def test_systemd_stops_the_whole_job_with_its_authorization(self) -> None:
        mount = (FILES / renewal.MOUNT).read_text()
        self.assertIn(f"Where={self.root_path}", mount)
        self.assertIn("BindsTo=trust-kms.service", mount)
        self.assertIn("After=trust-kms.service", mount)
        self.assertIn(
            f"ConditionPathExists={self.lock_path.with_suffix('.arm')}", mount
        )
        self.assertIn(f"PropagatesStopTo={renewal.TIMER} {renewal.SERVICE}", mount)
        self.assertIn("mode=0700,uid=0,gid=0,noswap", mount)
        self.assertIn(
            f"ReadWritePaths=/var/lib/trust-kms/acme-production {self.root_path}",
            (FILES / renewal.SERVICE).read_text(),
        )
        for name in (renewal.TIMER, renewal.SERVICE):
            unit = (FILES / name).read_text()
            self.assertIn(f"Requisite={renewal.MOUNT} trust-kms.service", unit)
            self.assertIn(f"After={renewal.MOUNT} trust-kms.service", unit)
            self.assertNotIn("[Install]", unit)
        self.assertIn(
            "OnCalendar=*-*-* 00,12:00:00 UTC", (FILES / renewal.TIMER).read_text()
        )
        launcher = (FILES / "trust-kms-acme-state").read_text()
        self.assertIn(f"BindsTo={renewal.SERVICE}", launcher)
        self.assertIn(f"After={renewal.SERVICE}", launcher)
        self.assertIn("--unit=trust-kms-acme-state ", launcher)

    def test_smoke_checks_the_authorized_session_and_live_leaf_without_reload(
        self,
    ) -> None:
        data = renewal.inputs(self.raw)
        report = {
            "timer": "active",
            "next_check": "tomorrow",
            "job": "inactive",
            "result": "success",
        }
        with (
            patch.object(renewal, "status", return_value=report),
            patch.object(renewal, "selected") as selected,
            patch.object(renewal.acme, "verify_chain"),
            patch.object(renewal, "fingerprint", return_value="expected"),
            patch.object(renewal, "active", return_value="expected") as active,
            patch.object(renewal, "served", return_value="expected") as served,
            patch("builtins.print"),
        ):
            renewal.smoke(data)
            selected.assert_called_once_with("wrapped-id")
            active.assert_called_once_with("authorized")
            served.return_value = "different"
            with self.assertRaises(ValueError):
                renewal.smoke(data)
            served.return_value = "expected"
            report["result"] = "exit-code"
            with self.assertRaises(ValueError):
                renewal.smoke(data)

    def test_tls_authorization_has_one_automatic_renewal_path(self) -> None:
        def command(target: str) -> str:
            return subprocess.run(
                ["make", "-sn", "-C", str(FILES.parents[1]), target, "HOST=ups-aux"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout

        authorize = command("kms-tls-authorize")
        self.assertIn(
            "--environment production --mode recover --activate-tls", authorize
        )
        self.assertNotIn("--enable-renewal", authorize)
        self.assertIn(
            "systemctl --wait start trust-kms-renew.service",
            command("kms-renewal-check"),
        )
        for action in ("stop", "smoke", "status"):
            self.assertIn(
                f"/usr/local/sbin/trust-kms-renew {action}",
                command(f"kms-renewal-{action}"),
            )
