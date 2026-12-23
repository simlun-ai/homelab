"""Exercise the opt-in Garage test without a cluster or live credentials."""

import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import call, patch

import backup_garage_system_test as garage


class GarageSystemTest(unittest.TestCase):
    def setUp(self) -> None:
        self.output = io.StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))
        self.cli = self.enterContext(patch.object(subprocess, "check_output"))
        self.cli.return_value = b'{"accessKeyId":"fake-id","secretAccessKey":"private"}'
        self.client = self.enterContext(patch.object(garage.boto3, "client"))
        self.s3 = self.client.return_value
        self.enterContext(
            patch.object(garage.secrets, "token_bytes", side_effect=bytes)
        )
        self.s3.download_fileobj.side_effect = self.download
        self.s3.get_object.side_effect = self.get_object

    def uploaded(self, bucket: str, key: str) -> bytes:
        stream, target, path = self.s3.upload_fileobj.call_args.args
        self.assertEqual((bucket, key), (target, path))
        return stream.getvalue()

    def download(
        self, bucket: str, path: str, dest: io.BytesIO, **kwargs: object
    ) -> None:
        dest.write(self.uploaded(bucket, path))

    def get_object(
        self, *, Bucket: str, Key: str, ChecksumMode: str
    ) -> dict[str, io.BytesIO]:
        self.assertEqual(ChecksumMode, "ENABLED")
        return {"Body": io.BytesIO(self.uploaded(Bucket, Key))}

    def tearDown(self) -> None:
        for secret in ("fake-id", "private"):
            self.assertNotIn(secret, self.output.getvalue())
            self.assertNotIn(secret, str(self.cli.call_args_list))

    def check_cleanup(self, sizes: tuple[int, ...] = (17, 1)) -> None:
        commands = [c.args[0][9:] for c in self.cli.call_args_list]
        bucket = commands[0][-1]
        self.assertEqual(
            commands[-2:],
            [
                ["key", "delete", "--yes", bucket],
                ["bucket", "delete", "--yes", bucket],
            ],
        )
        self.assertEqual(
            self.s3.delete_object.call_args_list,
            [call(Bucket=bucket, Key=f"nested/check + å {size}.bin") for size in sizes],
        )

    def test_runner_uses_backup_session_and_propagates_failure(self) -> None:
        def fail(kubectl: str, fd: int) -> bool:
            self.assertEqual(kubectl, "pinned-kubectl")
            self.assertEqual(os.pread(fd, 100, 0), b"backup-client")
            return False

        with (
            patch("sys.argv", ["test", "--ram-root", "/dev/shm"]),
            patch.object(garage.bootstrap, "harden") as harden,
            patch.object(
                garage.bootstrap, "executable", return_value="pinned-kubectl"
            ) as binary,
            patch.object(
                garage.cluster_clients, "get_kubeconfig", return_value=b"backup-client"
            ) as client,
            patch.object(garage, "check", side_effect=fail) as check,
        ):
            self.assertEqual(garage.main(), 1)
        harden.assert_called_once()
        binary.assert_called_once_with(garage.backup.SCOPE / "bin/kubectl", "kubectl")
        client.assert_called_once_with("backup", Path("/dev/shm"))
        check.assert_called_once()

    def test_scoped_key_signed_transfers_and_cleanup(self) -> None:
        before = datetime.now(UTC)
        self.assertTrue(garage.check("kubectl", 7), self.output.getvalue())
        commands = [c.args[0][9:] for c in self.cli.call_args_list]
        bucket = commands[0][-1]
        self.assertRegex(bucket, r"^garage-check-[0-9a-f]{20}$")
        self.assertEqual(commands[0], ["bucket", "create", bucket])
        self.assertEqual(commands[1][:2], ["json-api", "CreateKey"])
        payload = json.loads(commands[1][2])
        self.assertEqual(payload["name"], bucket)
        issued = datetime.fromisoformat(payload["expiration"]) - timedelta(hours=1)
        self.assertLessEqual(before, issued)
        self.assertLessEqual(issued, datetime.now(UTC))
        self.assertEqual(
            commands[2],
            ["bucket", "allow", bucket, "--key", bucket, "--read", "--write"],
        )
        for c in self.cli.call_args_list:
            self.assertEqual(
                c.args[0][:9],
                [
                    "kubectl",
                    "--kubeconfig",
                    "/proc/self/fd/7",
                    "-n",
                    "garage",
                    "exec",
                    "garage-0",
                    "--",
                    "/garage",
                ],
            )
            self.assertEqual(c.kwargs["pass_fds"], (7,))
            self.assertEqual(c.kwargs["stderr"], subprocess.PIPE)
        opts = self.client.call_args.kwargs
        self.assertEqual(opts["endpoint_url"], "https://s3.k8s-aux.simlun.se")
        self.assertEqual(opts["region_name"], "garage")
        self.assertIsNot(opts.get("verify"), False)
        self.assertEqual(opts["aws_access_key_id"], "fake-id")
        self.assertEqual(opts["aws_secret_access_key"], "private")
        cfg = opts["config"]
        self.assertEqual(cfg.signature_version, "s3v4")
        self.assertEqual(cfg.s3["addressing_style"], "path")
        self.assertEqual(cfg.response_checksum_validation, "when_supported")
        self.assertEqual(self.s3.upload_fileobj.call_count, 2)
        for size, upload in zip(
            (1, 17), self.s3.upload_fileobj.call_args_list, strict=True
        ):
            self.assertEqual(len(upload.args[0].getbuffer()), size << 20)
            self.assertEqual(upload.args[1:], (bucket, f"nested/check + å {size}.bin"))
            self.assertEqual(upload.kwargs["Config"].multipart_threshold, 8 << 20)
            self.assertEqual(upload.kwargs["Config"].multipart_chunksize, 8 << 20)
        self.assertEqual(self.s3.download_fileobj.call_count, 2)
        self.assertEqual(
            self.s3.get_object.call_args_list,
            [
                call(
                    Bucket=bucket,
                    Key=f"nested/check + å {size}.bin",
                    ChecksumMode="ENABLED",
                )
                for size in (1, 17)
            ],
        )
        self.check_cleanup()
        self.assertIn("PASS cleanup", self.output.getvalue())

    def test_wrong_content_fails_even_when_length_matches(self) -> None:
        self.s3.get_object.side_effect = [
            {"Body": io.BytesIO(bytes(1 << 20))},
            {"Body": io.BytesIO(b"x" * (17 << 20))},
        ]
        self.assertFalse(garage.check("kubectl", 7))
        self.assertIn("FAIL at 17 MiB single GET", self.output.getvalue())
        self.check_cleanup()

    def test_sdk_error_does_not_disclose_credentials(self) -> None:
        self.s3.get_object.side_effect = RuntimeError("private")
        self.assertFalse(garage.check("kubectl", 7))
        self.assertIn("FAIL at 1 MiB single GET", self.output.getvalue())
        self.check_cleanup((1,))

    def test_cleanup_continues_after_object_deletion_fails(self) -> None:
        self.s3.delete_object.side_effect = [RuntimeError("private"), None]
        self.assertFalse(garage.check("kubectl", 7))
        self.assertIn("FAIL at cleanup", self.output.getvalue())
        self.check_cleanup()

    def test_malformed_key_response_still_cleans_up(self) -> None:
        self.cli.return_value = b"private"
        self.assertFalse(garage.check("kubectl", 7))
        self.assertEqual(
            [c.args[0][9:11] for c in self.cli.call_args_list[2:]],
            [["key", "delete"], ["bucket", "delete"]],
        )
        self.client.assert_not_called()

    def test_failed_creation_never_deletes_an_existing_bucket(self) -> None:
        self.cli.side_effect = subprocess.CalledProcessError(1, ["private"])
        self.assertFalse(garage.check("kubectl", 7))
        self.cli.assert_called_once()
        self.client.assert_not_called()
