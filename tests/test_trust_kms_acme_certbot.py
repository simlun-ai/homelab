"""Verify the coordinator's Certbot and protected workspace boundaries."""

import base64
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import trust_kms_acme_certbot as acme
import trust_kms_acme_state_remote as remote


class CertbotTests(unittest.TestCase):
    def test_certbot_uses_only_scoped_paths(self) -> None:
        workspace = Path("/example/private-ram")
        for environment in ("staging", "production"):
            for renew in (False, True):
                with self.subTest(environment=environment, renew=renew):
                    command = acme.certbot_command(
                        workspace,
                        "test@example.org",
                        renew=renew,
                        environment=environment,
                    )
                    self.assertEqual(
                        command[command.index("--config") + 1], "/dev/null"
                    )
                    for kind in ("config", "work", "logs"):
                        self.assertEqual(
                            command[command.index(f"--{kind}-dir") + 1],
                            str(workspace / kind),
                        )

    def test_child_failures_report_stage_without_secret_output(self) -> None:
        secret = b"private-token-and-child-output"
        request = json.dumps(
            {
                "email": "test@example.org",
                "token": base64.b64encode(b"public-dummy-token").decode(),
                "state": None,
            }
        ).encode()
        for failure, diagnostic in (
            (
                subprocess.TimeoutExpired(
                    "certbot", acme.CERTBOT_TIMEOUT, secret, secret
                ),
                "timed out during Certbot issuance after 150 seconds",
            ),
            (
                subprocess.CalledProcessError(1, "certbot", secret, secret),
                "failed during Certbot issuance with exit status 1",
            ),
            (OSError(secret.decode()), "failed during Certbot issuance"),
        ):
            with (
                self.subTest(failure=type(failure).__name__),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = Path(directory)
                workspace = root / "session"
                output, errors = io.BytesIO(), io.StringIO()
                with (
                    patch.object(acme, "RAM_ROOT", root),
                    patch.object(acme, "require_coordinator_hardening"),
                    patch.object(acme, "require_noswap_mount"),
                    patch.object(remote, "WORKSPACE", workspace),
                    patch.object(remote.resource, "setrlimit"),
                    patch.object(remote.os, "umask"),
                    patch.object(remote.sys, "argv", ["state-remote", "production"]),
                    patch.object(remote.sys, "stdin", Mock(buffer=io.BytesIO(request))),
                    patch.object(remote.sys, "stdout", Mock(buffer=output)),
                    patch.object(remote.sys, "stderr", errors),
                    patch.object(remote.subprocess, "run", side_effect=failure) as run,
                ):
                    self.assertEqual(remote.main(), 1)
                run.assert_called_once()
                self.assertEqual(run.call_args.kwargs["stdout"], subprocess.DEVNULL)
                self.assertEqual(run.call_args.kwargs["stderr"], subprocess.DEVNULL)
                self.assertIn(diagnostic, errors.getvalue())
                self.assertNotIn(secret.decode(), errors.getvalue())
                self.assertEqual(output.getvalue(), b"")
                self.assertFalse(workspace.exists())

    def test_mount_check_requires_noswap_on_the_held_tmpfs(self) -> None:
        for entries in (
            "42 1 0:2 / /run rw - tmpfs tmpfs rw",
            "42 1 0:2 / /run rw - ext4 /dev/sda rw,noswap",
            "43 1 0:2 / /run rw - tmpfs tmpfs rw,noswap",
        ):
            with (
                self.subTest(entries=entries),
                patch.object(Path, "read_text", side_effect=["mnt_id:\t42\n", entries]),
                self.assertRaises(acme.AcmeError),
            ):
                acme.require_noswap_mount(9)
        with patch.object(
            Path,
            "read_text",
            side_effect=["mnt_id:\t42\n", "42 1 0:2 / /run rw - tmpfs tmpfs rw,noswap"],
        ):
            acme.require_noswap_mount(9)

    def test_failed_ram_preflight_never_reads_credentials_or_starts_certbot(
        self,
    ) -> None:
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(acme, "RAM_ROOT", Path(directory)),
            patch.object(acme, "require_coordinator_hardening"),
            patch.object(acme, "require_noswap_mount", side_effect=acme.AcmeError()),
            patch.object(remote.resource, "setrlimit"),
            patch.object(remote.os, "umask"),
            patch.object(remote.sys, "argv", ["state-remote", "production"]),
            patch.object(remote.sys, "stdin") as stdin,
            patch.object(remote.subprocess, "run") as run,
            patch("builtins.print"),
        ):
            self.assertEqual(remote.main(), 1)
            stdin.buffer.read.assert_not_called()
            run.assert_not_called()
