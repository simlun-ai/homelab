"""Authorization-scoped RAM and service dependencies, with disposable inputs."""

import base64
import fcntl
import io
import json
import os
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
        fail_timer = True

        def systemctl(action: str, unit: str) -> str:
            if fail_timer and action == "start" and unit == renewal.TIMER:
                raise RuntimeError("Timer failed")
            if action == "stop":
                self.assertEqual(unit, renewal.MOUNT)
                self.credential.unlink(missing_ok=True)
            if action == "is-active":
                self.assertEqual(self.credential.read_bytes(), self.raw)
                return "active"
            return ""

        with (
            patch.object(renewal, "selected"),
            patch.object(renewal.acme, "verify_chain"),
            patch.object(renewal, "activate") as activate,
            patch.object(renewal, "systemctl", side_effect=systemctl) as control,
            patch.object(Path, "is_mount", side_effect=[False, True] * 3),
            patch.object(
                renewal.os,
                "fstat",
                return_value=SimpleNamespace(st_uid=0, st_mode=0o700),
            ),
            patch.object(renewal.acme, "require_noswap_mount"),
        ):
            with self.assertRaises(RuntimeError):
                renewal.arm(self.raw)
            activate.assert_not_called()
            self.assertEqual(control.call_args, call("stop", renewal.MOUNT))
            self.assertFalse(self.credential.exists())
            fail_timer = False
            activate.side_effect = [ValueError(), None]
            with self.assertRaises(ValueError):
                renewal.arm(self.raw)
            self.assertEqual(control.call_args, call("stop", renewal.MOUNT))
            self.assertFalse(self.credential.exists())
            renewal.arm(self.raw)
            self.assertEqual(self.credential.read_bytes(), self.raw)
            self.assertEqual(self.credential.stat().st_mode & 0o777, 0o600)
            self.assertEqual(control.call_args, call("is-active", renewal.TIMER))
            self.assertFalse(renewal.LOCK.with_suffix(".arm").exists())

    def test_lost_activation_reply_and_repair_of_unarmed_listener(self) -> None:
        data = renewal.inputs(self.raw)
        disabled = dict(instance="authorized", tls_state="disabled", kms_state="locked")
        live = dict(
            instance="authorized",
            tls_state="active",
            kms_state="locked",
            fingerprint="target",
        )
        with (
            patch.object(renewal, "identity", return_value=(b"key", b"seed")),
            patch.object(renewal.acme, "check_successor"),
            patch.object(renewal, "fingerprint", return_value="target"),
            patch.object(renewal, "listener") as listener,
            patch.object(renewal, "reconcile") as reconcile,
        ):
            listener.side_effect = [disabled, ConnectionError(), live]
            renewal.activate(data, b"chain")
            reconcile.assert_not_called()
            listener.side_effect = [live]
            renewal.activate(data, b"chain")
            reconcile.assert_called_once_with("authorized", b"chain")
            for wrong in ({"instance": "stale"}, {"kms_state": "active"}):
                listener.side_effect = [live | wrong]
                with self.assertRaises(ValueError):
                    renewal.activate(data, b"chain")
            listener.side_effect = [disabled, ConnectionError(), disabled]
            with self.assertRaises(ValueError):
                renewal.activate(data, b"chain")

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
            patch.object(renewal.sys, "argv", ["renew", "authorize"]),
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
        self.assertIn(
            "--unit=trust-kms-tls-authorize ", (FILES / "trust-kms-renew").read_text()
        )

    def test_smoke_checks_the_authorized_session_and_live_leaf_without_reload(
        self,
    ) -> None:
        self.credential.write_bytes(self.raw)
        fd = os.open(self.mount, os.O_DIRECTORY | os.O_RDONLY)
        self.addCleanup(os.close, fd)
        with patch.object(renewal, "renew", return_value=renewal.acme.renewal_mode()):
            renewal.run_check(fd)
        self.credential.write_bytes(b"unreadable as JSON")
        check = json.loads((self.mount / renewal.CHECK).read_bytes())
        self.assertEqual(
            check,
            {
                "instance": "authorized",
                "record": "wrapped-id",
                "generation": "initial",
                "mode": renewal.acme.renewal_mode(),
            },
        )
        report = {
            "mounted": True,
            "credentials": True,
            "timer": "active",
            "next_check": "tomorrow",
            "job": "inactive",
            "result": "success",
        }
        with (
            patch.object(renewal, "status", return_value=report),
            patch.object(renewal.records, "access") as observe,
            patch.object(renewal, "workspace") as workspace,
            patch.object(renewal, "inputs") as inputs,
            patch.object(renewal.sys, "argv", ["renew", "smoke"]),
            patch.object(renewal.os, "geteuid", return_value=0),
            patch.object(renewal.os, "umask"),
            patch.object(renewal.resource, "setrlimit"),
            patch.object(renewal.acme, "verify_chain"),
            patch.object(renewal, "fingerprint", return_value="expected"),
            patch.object(renewal, "active", return_value="expected") as active,
            patch.object(renewal, "served", return_value="expected") as served,
            patch("builtins.print"),
        ):
            self.assertEqual(renewal.main(), 0)
            workspace.assert_not_called()
            inputs.assert_not_called()
            observe.assert_called_once_with(
                "observe-chain", b"wrapped-id", environment="production"
            )
            active.assert_called_once_with("authorized")
            served.return_value = "different"
            with self.assertRaises(ValueError):
                renewal.smoke()
            served.return_value = "expected"
            report["result"] = "exit-code"
            with self.assertRaises(ValueError):
                renewal.smoke()

    def test_smoke_requires_current_authorization_policy_and_completed_check(
        self,
    ) -> None:
        self.credential.write_bytes(self.raw)
        fd = os.open(self.mount, os.O_DIRECTORY | os.O_RDONLY)
        self.addCleanup(os.close, fd)

        def field(action: str, unit: str, option: str, name: str, value: str) -> str:
            return {
                "ActiveState": "active" if unit == renewal.TIMER else "inactive",
                "NextElapseUSecRealtime": "tomorrow",
                "ExecMainStartTimestamp": "yesterday",
                "Result": "success",
            }[name]

        with (
            patch.object(renewal, "systemctl", side_effect=field),
            patch.object(Path, "is_mount", return_value=True),
            patch.object(renewal.acme, "PRODUCTION_RENEWAL_PAUSED", True),
            patch.object(renewal, "renew", return_value="verify-only") as job,
            patch.object(renewal.records, "access"),
            patch.object(renewal.acme, "verify_chain"),
            patch.object(renewal, "fingerprint", return_value="expected"),
            patch.object(renewal, "active", return_value="expected"),
            patch.object(renewal, "served", return_value="expected"),
            patch("builtins.print"),
        ):
            with self.assertRaises(ValueError):
                renewal.smoke()  # systemd remembers the old authorization
            renewal.run_check(fd)
            renewal.smoke()
            with patch.object(renewal.acme, "PRODUCTION_RENEWAL_PAUSED", False):
                self.assertEqual(renewal.status()["last_check_mode"], "verify-only")
                with self.assertRaises(ValueError):
                    renewal.smoke()
                job.return_value = "publication-retry"
                renewal.run_check(fd)
                with self.assertRaises(ValueError):
                    renewal.smoke()
                job.return_value = "certbot"
                renewal.run_check(fd)
                renewal.smoke()
                with (
                    patch.object(renewal, "generation", return_value="new"),
                    self.assertRaises(ValueError),
                ):
                    renewal.smoke()
                job.side_effect = RuntimeError()
                with self.assertRaises(RuntimeError):
                    renewal.run_check(fd)
                self.assertIsNone(renewal.status()["last_check_mode"])
                with self.assertRaises(ValueError):
                    renewal.smoke()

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
