"""Exercise production restore selection with synthetic backup metadata."""

import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import trust_openbao as openbao
import trust_openbao_restore as restore
from homelab.secret_inventory import TransitCheck

SNAPSHOT = "1" * 64
RAFT = b"synthetic snapshot"
DIGEST = hashlib.sha256(RAFT).hexdigest()
CREATED_AT = 1_800_000_000
VERSION = "2.7.3"


class RestoreVerificationTests(unittest.TestCase):
    def test_require_the_independent_record_before_initialization_or_verification(
        self,
    ) -> None:
        with (
            TemporaryDirectory() as directory,
            patch.object(openbao, "RECORDS", Path(directory)),
            patch.object(openbao.secrets, "require_private_repository"),
            patch.object(openbao.secrets, "harden"),
            patch.object(openbao.secrets, "executable", return_value="unwrap"),
            patch.object(restore, "download", return_value=(SNAPSHOT, RAFT)),
            patch.object(restore.cluster_clients, "get_kubeconfig") as credentials,
            patch.object(restore, "restore") as initialize,
            patch.object(sys, "argv", ["restore", "production"]),
            redirect_stderr(io.StringIO()) as output,
        ):
            self.assertEqual(restore.main(), 1)
            self.assertIn("Recover the original", output.getvalue())
            with self.assertRaisesRegex(ValueError, "Recover the original"):
                restore.verify(["kubectl"], 3, "unwrap")
        credentials.assert_not_called()
        initialize.assert_not_called()

    def test_in_pod_verification_requires_decryption_by_each_original_version(
        self,
    ) -> None:
        checks = {
            TransitCheck("talos-pi", 1): "vault:v1:b25l",
            TransitCheck("talos-pi", 3): "vault:v3:dHdv",
        }
        token = b"token-fixture"
        # Exercise the actual shell. Only the original key can read the stored message.
        original = True
        seen: list[str] = []

        def exec_pod(
            argv: list[str], stage: str, *, data: bytes, fd: int, timeout: int
        ) -> None:
            self.assertIn("pod/openbao-0", argv)
            self.assertEqual(fd, 3)
            self.assertNotIn(token.decode(), str(argv))
            self.assertTrue(data.startswith(token + b"\n"))
            shell = argv[argv.index("--") + 1 :]
            self.assertEqual(shell[:2], ["sh", "-ec"])
            self.assertNotIn("transit/encrypt", shell[2])
            if shell[3] == "verify":
                self.assertIn("bao token lookup", shell[2])
                self.assertIn("workload-kv/data/trust/zot/publisher-password", shell[2])
                return
            ciphertext = data.split(b"\n", 1)[1].decode()
            self.assertNotIn(ciphertext, str(argv))
            seen.append(ciphertext)
            check = next(c for c, saved in checks.items() if ciphertext == saved)
            expected = restore.kms.check_message(check)
            stub = """
bao() {
    test "$BAO_TOKEN" = token-fixture || return 1
    test "$1" = write || return 1
    case "$*" in
        *"transit/decrypt/talos-pi ciphertext=-") ;;
        *) return 1 ;;
    esac
    test "$(cat)" = "$SAVED" || return 1
    printf '%s' "$RESPONSE"
}
"""
            shell[2] = stub + shell[2]
            result = subprocess.run(
                shell,
                input=data,
                capture_output=True,
                timeout=timeout,
                env={
                    "SAVED": ciphertext,
                    "RESPONSE": expected if original else "wrong",
                },
            )
            if result.returncode:
                raise RuntimeError(stage)

        with (
            patch.object(restore, "recovery_checks", return_value=checks),
            patch.object(openbao, "bootstrap_token", return_value=token),
            patch.object(restore, "run", side_effect=exec_pod),
            redirect_stdout(io.StringIO()) as output,
        ):
            restore.verify(["kubectl"], 3, "unwrap")
            self.assertEqual(seen, list(checks.values()))
            original = False
            with self.assertRaisesRegex(RuntimeError, "talos-pi v1"):
                restore.verify(["kubectl"], 3, "unwrap")
        self.assertNotIn(token.decode(), output.getvalue())
        self.assertNotIn("vault:", output.getvalue())


class RestoreSelectionTests(unittest.TestCase):
    def test_selects_latest_completed_backup_and_checks_its_digest(self) -> None:
        with (
            patch.object(
                restore, "restic_reader", return_value=(["restic"], b"fixture")
            ),
            patch.object(restore.time, "time", return_value=CREATED_AT + 1),
            patch.object(restore, "run", side_effect=self.responses()) as run,
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(
                restore.download("unwrap", VERSION, None), (SNAPSHOT, RAFT)
            )
        self.assertEqual(
            run.call_args_list[0].args[0],
            [
                "restic",
                "snapshots",
                "--json",
                "--host",
                "trust-openbao",
                "--tag",
                "trust-openbao-complete",
                "--latest",
                "1",
            ],
        )
        self.assertIn(f"sha256={DIGEST} created_at={CREATED_AT}", output.getvalue())
        self.assertNotIn("fixture", output.getvalue())

    def test_explicit_snapshot_must_match_its_receipt(self) -> None:
        with (
            patch.object(
                restore, "restic_reader", return_value=(["restic"], b"fixture")
            ),
            patch.object(restore.time, "time", return_value=CREATED_AT + 1),
            patch.object(restore, "run", side_effect=self.responses()) as run,
            self.assertRaisesRegex(ValueError, "metadata differs"),
        ):
            restore.download("unwrap", VERSION, SNAPSHOT, "0" * 64)
        self.assertEqual(run.call_args_list[0].args[0][-1], SNAPSHOT)
        self.assertEqual(run.call_count, 2)

    def test_corrupted_raft_is_rejected(self) -> None:
        with (
            patch.object(
                restore, "restic_reader", return_value=(["restic"], b"fixture")
            ),
            patch.object(restore.time, "time", return_value=CREATED_AT + 1),
            patch.object(restore, "run", side_effect=self.responses(raft=b"corrupted")),
            self.assertRaisesRegex(ValueError, "SHA-256 mismatch"),
        ):
            restore.download("unwrap", VERSION, None)

    def test_recorded_rollback_volume_is_rejected_before_target_lookup(self) -> None:
        with (
            patch.object(
                restore,
                "kube_json",
                return_value={"spec": {"volumeName": restore.OLD_VOLUME}},
            ) as get,
            self.assertRaisesRegex(ValueError, "new provisioned"),
        ):
            restore.target(["kubectl"], 3)
        get.assert_called_once()

    def test_prefers_wrapped_locator_over_legacy_environment_value(self) -> None:
        locator = (
            f"s3:https://{'0' * 32}.r2.cloudflarestorage.com/example/trust-openbao"
        )
        legacy = locator.replace("/example/", "/legacy/")
        with TemporaryDirectory() as directory:
            record = Path(directory) / "fixture.json"
            record.touch()
            with (
                patch.dict(os.environ, {"R2_REPOSITORY": legacy}),
                patch.object(openbao, "R2_REPOSITORY_RECORD", (record, "fixture")),
                patch.object(openbao.secrets, "require_private_repository"),
                patch.object(
                    openbao.secrets, "recover_bundle", return_value=locator.encode()
                ),
                redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(openbao.recover_repository("unwrap", 3), locator)
            self.assertNotIn(locator, output.getvalue())

    def test_accepts_legacy_locator_when_wrapped_record_is_absent(self) -> None:
        legacy = f"s3:https://{'0' * 32}.r2.cloudflarestorage.com/legacy/trust-openbao"
        with TemporaryDirectory() as directory:
            record = Path(directory) / "missing.json"
            with (
                patch.dict(os.environ, {"R2_REPOSITORY": legacy}),
                patch.object(openbao, "R2_REPOSITORY_RECORD", (record, "fixture")),
                patch.object(openbao.secrets, "recover_bundle") as recover,
            ):
                self.assertEqual(openbao.recover_repository("unwrap", 3), legacy)
            recover.assert_not_called()

    @staticmethod
    def responses(*, raft: bytes = RAFT) -> list[bytes]:
        return [
            json.dumps(
                [
                    {
                        "id": SNAPSHOT,
                        "hostname": "trust-openbao",
                        "tags": ["trust-openbao-complete"],
                    }
                ]
            ).encode(),
            json.dumps(
                {
                    "created_at": CREATED_AT,
                    "openbao_version": VERSION,
                    "sha256": DIGEST,
                }
            ).encode(),
            raft,
        ]
