"""Exercise the opt-in DNS-01 test without cluster access or a Cloudflare token."""

import json
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import trust_dns01 as dns

NS = "trust-acme-check-0123456789abcdef0123"
OK = subprocess.CompletedProcess(["kubectl"], 0, stdout=b"")
ERROR = subprocess.CalledProcessError(1, ["kubectl"], stderr=b"private fixture")


class TrustDns01Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))
        self.random = self.enterContext(
            patch.object(
                dns.secrets,
                "token_hex",
                return_value=NS.removeprefix("trust-acme-check-"),
            )
        )
        self.kubectl = self.enterContext(
            patch.object(subprocess, "run", return_value=OK)
        )

    def check(self) -> bool:
        return dns.check("/pinned/kubectl", 3, Path("/proc/self/fd/4"), 4)

    def commands(self) -> list[list[str]]:
        return [call.args[0][5:] for call in self.kubectl.call_args_list]

    def test_scoped_client_and_staging_certificate(self) -> None:
        self.assertTrue(self.check())
        self.random.assert_called_once_with(10)
        issuers, create, request, wait, delete = self.commands()
        self.assertIn("clusterissuer/letsencrypt-staging", issuers)
        self.assertIn("clusterissuer/letsencrypt-production", issuers)
        self.assertEqual(create, ["create", "namespace", NS])
        self.assertEqual(request, ["-n", NS, "create", "-f", "-"])
        manifest = json.loads(self.kubectl.call_args_list[2].kwargs["input"])
        self.assertEqual(manifest["kind"], "Certificate")
        self.assertEqual(manifest["metadata"], {"name": "dns01-check", "namespace": NS})
        self.assertEqual(
            manifest["spec"],
            {
                "dnsNames": [f"{NS}.k8s-aux.simlun.se"],
                "issuerRef": {"kind": "ClusterIssuer", "name": "letsencrypt-staging"},
                "secretName": "dns01-check-tls",
            },
        )
        self.assertEqual(wait[:3], ["-n", NS, "wait"])
        self.assertIn("--for=condition=Ready", wait)
        self.assertIn("certificate/dns01-check", wait)
        self.assertIn("--timeout=300s", wait)
        self.assertEqual(delete, ["delete", "namespace", NS, "--timeout=90s"])
        for call in self.kubectl.call_args_list:
            self.assertEqual(call.args[0][0], "/pinned/kubectl")
            self.assertEqual(call.kwargs["pass_fds"], (3, 4))
            self.assertTrue(call.kwargs["check"])
            self.assertEqual(call.kwargs["stderr"], subprocess.DEVNULL)
            self.assertNotIn("KUBECONFIG", call.kwargs["env"])
            self.assertGreater(call.kwargs["timeout"], 0)

    def test_failed_prerequisites_never_delete_a_namespace(self) -> None:
        for steps in ([ERROR], [OK, ERROR]):
            self.kubectl.reset_mock()
            self.kubectl.side_effect = steps
            self.assertFalse(self.check())
            self.assertEqual(self.kubectl.call_count, len(steps))
            self.assertFalse(any("delete" in cmd for cmd in self.commands()))

    def test_timeout_reports_status_before_cleanup(self) -> None:
        status = subprocess.CompletedProcess(["kubectl"], 0, stdout=b"Order pending")
        self.kubectl.side_effect = [
            OK,
            OK,
            OK,
            subprocess.TimeoutExpired("kubectl", 315),
            status,
            OK,
        ]
        self.assertFalse(self.check())
        diagnose, delete = self.commands()[-2:]
        self.assertEqual(diagnose[:3], ["-n", NS, "get"])
        self.assertIn("challenge", diagnose[3])
        self.assertNotIn("secret", " ".join(diagnose))
        self.assertIn("Order pending", self.output.getvalue())
        self.assertEqual(delete[:3], ["delete", "namespace", NS])

    def test_cleanup_after_failed_request_and_diagnostics_or_interrupt(self) -> None:
        for steps in (
            [OK, OK, ERROR, ERROR, OK],
            [OK, OK, OK, KeyboardInterrupt(), OK],
        ):
            self.kubectl.reset_mock()
            self.kubectl.side_effect = steps
            self.assertFalse(self.check())
            self.assertEqual(self.commands()[-1][:3], ["delete", "namespace", NS])
        self.assertNotIn("private fixture", self.output.getvalue())

    def test_cleanup_failure_fails_the_test(self) -> None:
        self.kubectl.side_effect = [OK, OK, OK, OK, ERROR]
        self.assertFalse(self.check())
        self.assertIn(f"FAIL cleanup. Check namespace {NS}", self.output.getvalue())

    def test_entrypoint_uses_trust_and_propagates_failure(self) -> None:
        root = Path("/dev/shm")
        with (
            patch.object(dns.sys, "argv", ["test", "--ram-root", str(root)]),
            patch.object(dns.bootstrap, "harden") as harden,
            patch.object(os, "umask"),
            patch.object(
                dns.bootstrap, "executable", return_value="/pinned/kubectl"
            ) as binary,
            patch.object(
                dns.cluster_clients, "get_kubeconfig", return_value=b"fixture"
            ) as client,
        ):
            self.kubectl.side_effect = ERROR
            self.assertEqual(dns.main(), 1)
        harden.assert_called_once_with()
        binary.assert_called_once_with(
            dns.trust_clients.SCOPE / "bin/kubectl", "kubectl"
        )
        client.assert_called_once_with("trust", root)
        for fd in self.kubectl.call_args.kwargs["pass_fds"]:
            with self.assertRaises(OSError):
                os.fstat(fd)
