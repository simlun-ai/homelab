"""Protected descriptor tests with disposable bytes, never real credentials."""

import base64
import errno
import importlib.util
import json
import os
import subprocess
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/trust_talos_config.py"
spec = importlib.util.spec_from_file_location("trust_talos_config", SCRIPT)
assert spec is not None and spec.loader is not None
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

from test_trust_talos_credentials import fixtures  # noqa: E402


class TalosConfigTests(unittest.TestCase):
    def test_child_reads_only_explicitly_inherited_descriptor(self) -> None:
        with module.memory_file(b"disposable") as fd:
            result = module.secrets.capture_bundle(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    "import os,sys; sys.stdout.buffer.write(os.read(int(sys.argv[1]), 100))",
                    str(fd),
                ],
                timeout=5,
                pass_fds=(fd,),
            )
        self.assertEqual(result, b"disposable")

    def test_descriptor_is_private_immutable_and_closed(self) -> None:
        with module.memory_file(b"disposable") as fd:
            self.assertEqual(os.fstat(fd).st_mode & 0o777, 0o600)
            self.assertEqual(os.read(fd, 100), b"disposable")
            with self.assertRaises(OSError) as error:
                os.write(fd, b"change")
            self.assertEqual(error.exception.errno, errno.EPERM)
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_descriptor_closes_on_failure(self) -> None:
        fd = -1
        with self.assertRaises(ValueError):
            with module.memory_file(b"disposable") as fd:
                raise ValueError("disposable failure")
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_generation_passes_only_descriptor_and_public_arguments(self) -> None:
        with patch.object(
            module.common_config.bootstrap, "capture_bundle", return_value=b"output"
        ) as capture:
            self.assertEqual(
                module.generate("/abs/talosctl", b"disposable", "controlplane"),
                b"output",
            )
        argv = capture.call_args.args[0]
        (fd,) = capture.call_args.kwargs["pass_fds"]
        self.assertEqual(argv[argv.index("--with-secrets") + 1], f"/proc/self/fd/{fd}")
        self.assertEqual(argv[-2:], ["--output", "-"])
        self.assertNotIn("disposable", " ".join(argv))
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_validation_failure_closes_descriptor(self) -> None:
        with patch.object(
            module.subprocess, "run", side_effect=subprocess.CalledProcessError(1, [])
        ) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                module.validate_machine("/abs/talosctl", b"disposable")
        (fd,) = run.call_args.kwargs["pass_fds"]
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_install_apply_uses_only_the_fixed_node_and_inherited_config(self) -> None:
        def check_call(
            argv: list[str], *, pass_fds: tuple[int, ...], **_: object
        ) -> None:
            (fd,) = pass_fds
            self.assertEqual(
                argv,
                [
                    "/abs/talosctl",
                    "apply-config",
                    "--insecure",
                    "--nodes",
                    "10.10.0.10",
                    "--file",
                    f"/proc/self/fd/{fd}",
                ],
            )
            self.assertEqual(os.read(fd, 100), b"disposable config")

        with patch.object(module.subprocess, "run", side_effect=check_call) as run:
            module.apply_install("/abs/talosctl", b"disposable config")
        run.assert_called_once()
        (fd,) = run.call_args.kwargs["pass_fds"]
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_install_preflight_rejects_a_different_node(self) -> None:
        with patch.object(
            module.secrets,
            "capture_bundle",
            return_value=b"spec: {uuid: 11111111-1111-4111-8111-111111111111}",
        ):
            with self.assertRaises(module.secrets.PreflightError):
                module.check_install_node("/abs/talosctl")

    def test_client_metadata_requires_admin_context_and_unexpired_certificate(
        self,
    ) -> None:
        _, crt, _, issued = fixtures()
        encoded = base64.b64encode(crt).decode()
        client = f"contexts:\n  {module.CLUSTER}:\n    crt: {encoded}\n".encode()
        expiry = issued + timedelta(hours=8)
        valid = {
            "context": module.CLUSTER,
            "roles": ["os:admin"],
            "certNotAfter": expiry.date().isoformat(),
        }
        for info, now, succeeds in [
            (valid, issued, True),
            (valid, expiry - timedelta(seconds=1), True),
            (valid, expiry, False),
            (valid, issued - timedelta(seconds=1), False),
            ({**valid, "roles": ["os:reader"]}, issued, False),
            ({**valid, "context": "another-cluster"}, issued, False),
        ]:
            with (
                self.subTest(info=info, now=now),
                patch.object(module.common_config, "datetime") as clock,
                patch.object(
                    module.common_config.bootstrap,
                    "capture_bundle",
                    return_value=json.dumps(info).encode(),
                ),
            ):
                clock.now.return_value = now
                if succeeds:
                    module.validate_client("/abs/talosctl", client)
                else:
                    with self.assertRaises(ValueError):
                        module.validate_client("/abs/talosctl", client)


if __name__ == "__main__":
    unittest.main()
