"""Exercise the Trust DNS token handoff with a disposable kubectl process."""

import base64
import os
import subprocess
import sys
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cluster_clients
import trust_cert_manager
import trust_clients
from homelab.talos import bootstrap

KUBECTL = """
import base64, json, os, sys
from pathlib import Path

args = sys.argv[1:]
assert args[0] == "--kubeconfig" and Path(args[1]).read_bytes() == b"test-kubeconfig"
assert args[2] == "--cache-dir" and Path(args[3]).is_dir()
assert args[4:] == ["apply", "--server-side", "--field-manager=homelab-cert-manager",
                    "--force-conflicts", "-f", "-"]
assert os.environ["HOME"] == os.environ["TMPDIR"] == args[3]
data = json.load(sys.stdin)
value = data["data"]["api-token"]
token = base64.b64decode(value, validate=True).decode()
assert data == {
    "apiVersion": "v1", "kind": "Secret",
    "metadata": {"namespace": "cert-manager", "name": "trust-cert-manager-cloudflare"},
    "data": {"api-token": value},
}
for secret in (token, value, "test-kubeconfig"):
    assert secret not in repr(args) and secret not in repr(dict(os.environ))
assert "TF_VAR_cert_manager_cloudflare_token" not in os.environ
assert token in ("first-fixture", "second-fixture")
"""


class TokenRecoveryTests(unittest.TestCase):
    def test_cert_manager_token_recovery_uses_dedicated_record(self) -> None:
        with (
            patch.object(
                trust_clients.secrets,
                "executable",
                return_value="/disposable/homelab-unwrap",
            ),
            patch.object(
                trust_clients.secrets,
                "hsm_progress_terminal",
                return_value=nullcontext(2),
            ),
            patch.object(
                trust_clients.secrets,
                "recover_bundle",
                side_effect=(b"disposable-token", b"malformed\nrecord"),
            ) as recover,
        ):
            self.assertEqual(
                trust_clients.recover_cloudflare_token(), "disposable-token"
            )
            recover.assert_called_once_with(
                "/disposable/homelab-unwrap",
                record=trust_clients.ROOT
                / "secrets/wrapped/trust-cert-manager-cloudflare.json",
                key_id="homelab/v1/trust/cert-manager/dns-api/cloudflare/r1",
                stderr=2,
            )
            with self.assertRaises(trust_clients.secrets.PreflightError):
                trust_clients.recover_cloudflare_token()


class TrustCertManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.ram = Path(self.enterContext(TemporaryDirectory(dir="/dev/shm")))
        self.record = self.root / "record"
        self.record.touch()
        self.kubectl = self.root / "bin/kubectl"
        self.kubectl.parent.mkdir()
        self.kubectl.write_text(f"#!{sys.executable} -I\n" + KUBECTL)
        self.kubectl.chmod(0o700)
        self.enterContext(patch.object(trust_clients, "SCOPE", self.root))
        self.enterContext(patch.object(trust_clients, "CLOUDFLARE_RECORD", self.record))
        self.private = self.enterContext(
            patch.object(bootstrap, "require_private_repository")
        )
        self.client = self.enterContext(
            patch.object(
                cluster_clients, "get_kubeconfig", return_value=b"test-kubeconfig"
            )
        )
        self.recover = self.enterContext(
            patch.object(trust_clients, "recover_cloudflare_token")
        )

    def test_create_and_rotate_stream_only_to_trust(self) -> None:
        self.recover.side_effect = ("first-fixture", "second-fixture")
        with (
            patch.dict(os.environ, TF_VAR_cert_manager_cloudflare_token="stale"),
            redirect_stdout(StringIO()) as output,
        ):
            for _ in range(2):
                trust_cert_manager.install_token(self.ram)
                self.assertEqual(list(self.ram.iterdir()), [])
        self.private.assert_called_with(root=trust_clients.ROOT, record=self.record)
        self.client.assert_called_with("trust", self.ram)
        self.assertEqual(self.recover.call_count, 2)
        self.assertEqual(output.getvalue().count("Configured cert-manager/"), 2)
        self.assertNotIn("fixture", output.getvalue())

    def test_rejects_missing_or_linked_record_before_credentials(self) -> None:
        self.record.unlink()
        for linked in (False, True):
            if linked:
                self.record.symlink_to(self.kubectl)
            with self.assertRaises(bootstrap.PreflightError):
                trust_cert_manager.install_token(self.ram)
        self.client.assert_not_called()
        self.recover.assert_not_called()

    def test_failure_suppresses_diagnostics_and_closes_descriptors(self) -> None:
        token = "first-fixture"
        encoded = base64.b64encode(token.encode()).decode()
        self.recover.return_value = token
        with (
            patch.object(sys, "argv", ["install", "--ram-root", str(self.ram)]),
            patch.object(bootstrap, "harden") as harden,
            patch.object(os, "umask"),
            patch.object(
                subprocess, "run", side_effect=subprocess.CalledProcessError(1, [token])
            ) as run,
            redirect_stdout(StringIO()) as out,
            redirect_stderr(StringIO()) as err,
        ):
            self.assertEqual(trust_cert_manager.main(), 1)
        harden.assert_called_once_with()
        run.assert_called_once()
        opts = run.call_args.kwargs
        self.assertEqual(opts["stdout"], subprocess.DEVNULL)
        self.assertEqual(opts["stderr"], subprocess.DEVNULL)
        self.assertTrue(opts["check"])
        for fd in opts["pass_fds"]:
            with self.assertRaises(OSError):
                os.fstat(fd)
        self.assertEqual(list(self.ram.iterdir()), [])
        self.assertNotIn("Configured", out.getvalue())
        self.assertIn("Could not configure", err.getvalue())
        for secret in (token, encoded):
            self.assertNotIn(secret, out.getvalue() + err.getvalue())
