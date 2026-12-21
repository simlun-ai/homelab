"""Trust enrollment with a simulated maintenance node and disposable key."""

import unittest
from contextlib import nullcontext
from unittest.mock import patch

import trust_kms_node_operator as kms
import trust_talos_config as installer


class EnrollmentTests(unittest.TestCase):
    def test_enrollment_queries_the_install_node(self) -> None:
        report = f"spec: {{uuid: {kms.registration.NODE}}}".encode()
        key = bytes(32)
        with (
            patch.object(kms.os.path, "lexists", return_value=False),
            patch.object(kms.secrets, "capture_bundle", return_value=report) as query,
            patch.object(kms.os, "urandom", return_value=key),
            patch.object(
                kms.secrets, "hsm_progress_terminal", return_value=nullcontext(8)
            ),
            patch.object(kms.secrets, "wrap_bundle") as wrap,
            patch.object(kms, "recover", return_value=key),
        ):
            kms.enroll("/talosctl", "/wrap", "/unwrap")
        query.assert_called_once()
        args = query.call_args.args[0]
        self.assertEqual(args[args.index("--nodes") + 1], installer.INSTALL_NODE)
        wrap.assert_called_once()

    def test_wrong_uuid_stops_before_key_generation(self) -> None:
        with (
            patch.object(kms.os.path, "lexists", return_value=False),
            patch.object(
                kms.secrets, "capture_bundle", return_value=b"spec: {uuid: other}"
            ),
            patch.object(kms.os, "urandom") as generate,
            self.assertRaises(kms.secrets.PreflightError),
        ):
            kms.enroll("/talosctl", "/wrap", "/unwrap")
        generate.assert_not_called()

    def test_existing_record_stops_before_contacting_the_pi(self) -> None:
        with (
            patch.object(kms.os.path, "lexists", return_value=True),
            patch.object(kms.secrets, "capture_bundle") as query,
            self.assertRaises(FileExistsError),
        ):
            kms.enroll("/talosctl", "/wrap", "/unwrap")
        query.assert_not_called()
