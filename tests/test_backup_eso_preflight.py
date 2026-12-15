"""Check the temporary pod and public discovery output without live credentials."""

import json
import subprocess
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

import backup_eso_preflight as preflight


class BackupPreflight(unittest.TestCase):
    def test_pod_runs_without_credentials_and_verifies_https(self) -> None:
        spec = json.loads(preflight.probe_pod("test", "pinned"))["spec"]
        self.assertFalse(spec["automountServiceAccountToken"])
        self.assertTrue(spec["securityContext"]["runAsNonRoot"])
        container = spec["containers"][0]
        self.assertEqual(container["image"], "pinned")
        self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
        compile(container["command"][-1], "<probe>", "exec")
        self.assertIn("ssl.create_default_context()", container["command"][-1])

    def test_discovery_uses_authenticated_api_and_reports_only_metadata(self) -> None:
        output = StringIO()
        with (
            patch.object(
                subprocess,
                "check_output",
                side_effect=[
                    b"created",
                    b"terminated",
                    b"PASS: OpenBao reachable and unsealed\n",
                    b"deleted",
                    b'{"issuer":"https://issuer.test","jwks_uri":"https://issuer.test/keys"}',
                    b'{"keys":[{"kid":"test-key","kty":"RSA","alg":"RS256","n":"omit-me"}]}',
                ],
            ) as run,
            redirect_stdout(output),
        ):
            preflight.check("kubectl", 7, "pinned")
        self.assertEqual(run.call_args_list[-1].args[0][-1], "--raw=/openid/v1/jwks")
        self.assertTrue(
            all(call.kwargs["pass_fds"] == (7,) for call in run.call_args_list)
        )
        self.assertIn("test-key RSA RS256", output.getvalue())
        self.assertNotIn("omit-me", output.getvalue())

    def test_failed_probe_deletes_created_pod_and_stops_before_discovery(self) -> None:
        with (
            patch.object(
                subprocess,
                "check_output",
                side_effect=[
                    b"created",
                    b"terminated",
                    b"Unexpected OpenBao address",
                    b"Failed",
                    b"deleted",
                ],
            ) as run,
            redirect_stdout(StringIO()),
            self.assertRaises(ValueError),
        ):
            preflight.check("kubectl", 7, "pinned")
        pod = json.loads(run.call_args_list[0].kwargs["input"])["metadata"]["name"]
        self.assertIn("delete", run.call_args_list[-1].args[0])
        self.assertIn(pod, run.call_args_list[-1].args[0])
