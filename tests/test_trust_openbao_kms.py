"""Rehearse first enrollment and KMS access without a YubiKey or a cluster."""

import io
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import trust_openbao_kms as kms
from homelab import openbao
from homelab.secret_inventory import Declaration, Inventory, Transit, TransitCheck
from homelab.secret_references import KMS_REGISTRY

KEY = "transit/keys/talos-backup"
CONFIRM = "create transit/talos-backup\n"
CONFIG = "auth/talos-kms/config"
POLICY = "sys/policies/acl/talos-backup"
ROLE = "auth/talos-kms/role/talos-backup"
METADATA: dict[str, object] = {
    "name": "talos-backup",
    "type": "aes256-gcm96",
    "soft_deleted": False,
    "keys": {"1": 123},
    "latest_version": 1,
    "min_decryption_version": 1,
    "min_available_version": 0,
}


class KMSBootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data: dict[str, dict[str, object]] = {
            "sys/mounts": {"transit/": {"type": "transit"}},
            "sys/auth": {},
            KEY: dict(METADATA),
        }
        self.writes: list[str] = []
        self.enterContext(patch.dict(os.environ, KMS_CLUSTER="backup"))
        self.enterContext(patch.object(kms.trust.secrets, "harden"))
        self.enterContext(
            patch.object(kms.trust.secrets, "executable", return_value="unwrap")
        )
        self.token = self.enterContext(
            patch.object(kms.trust, "bootstrap_token", return_value=b"token-fixture")
        )
        self.client = self.enterContext(patch.object(openbao, "Client"))
        self.client.return_value.request.side_effect = self.request

    def request(
        self, method: str, path: str, payload: dict[str, object] | None = None
    ) -> object:
        if method == "GET":
            if path not in self.data:
                raise openbao.APIError(404)
            return {"data": self.data[path]}
        self.assertEqual(method, "POST")
        assert payload is not None
        self.writes.append(path)
        if path in ("sys/mounts/transit", "sys/auth/talos-kms"):
            table, _, name = path.rpartition("/")
            self.data[table][name + "/"] = payload
        elif path == KEY:
            self.assertNotIn(KEY, self.data)
            self.assertEqual(payload, {"type": "aes256-gcm96"})
            self.data[KEY] = dict(METADATA)
        else:
            self.assertIn(path, (CONFIG, POLICY, ROLE))
            self.data[path] = payload.copy()
        return None

    def run_action(self, action: str, *, success: bool = True, answer: str = "") -> str:
        output = io.StringIO()
        with (
            redirect_stdout(output),
            redirect_stderr(output),
            patch.object(
                kms,
                "open",
                create=True,
                side_effect=[io.StringIO(), io.StringIO(answer)],
            ),
        ):
            status = kms.main([action])
        text = output.getvalue()
        self.assertNotIn("token-fixture", text)
        self.assertEqual(status, 0 if success else 1, text)
        return text

    def test_select_only_registered_clusters_before_authorization(self) -> None:
        for cluster in ("", "unregistered", "../backup"):
            with (
                self.subTest(cluster=cluster),
                patch.dict(os.environ, KMS_CLUSTER=cluster),
            ):
                self.assertIn("KMS_CLUSTER", self.run_action("auth", success=False))
        with patch.object(
            kms, "load_inventory", side_effect=ValueError("token-fixture")
        ):
            self.assertIn("validate", self.run_action("create", success=False))
        self.token.assert_not_called()
        self.client.assert_not_called()

    def test_another_registered_cluster_uses_its_own_declaration(self) -> None:
        spec = Transit("aes256-gcm96", (1, 3))
        entry = Declaration("Test", spec, "snapshot", (KMS_REGISTRY,))
        inventory = Inventory((), {"transit/talos-pi": entry})
        self.assertEqual(kms.registered_key(inventory, "pi"), ("talos-pi", spec))
        with self.assertRaises(ValueError):
            kms.registered_key(inventory, "backup")

    def test_first_enrollment_requires_exact_confirmation_before_any_write(
        self,
    ) -> None:
        self.data["sys/mounts"].clear()
        del self.data[KEY]
        for answer in ("", "yes\n", "create transit/talos-pi\n"):
            self.assertIn(
                "cancelled", self.run_action("create", success=False, answer=answer)
            )
            self.assertFalse(self.writes)
        self.assertIn("CREATED", self.run_action("create", answer=CONFIRM))
        self.assertEqual(self.writes, ["sys/mounts/transit", KEY])
        self.assertEqual(self.data["sys/mounts"]["transit/"], {"type": "transit"})
        self.writes.clear()
        self.assertIn("UNCHANGED", self.run_action("create"))
        self.assertFalse(self.writes)

    def test_enrollment_rechecks_absence_and_verifies_creation(self) -> None:
        def concurrent_creation(name: str) -> None:
            self.assertEqual(name, "talos-backup")
            self.data[KEY] = dict(METADATA)

        del self.data[KEY]
        with patch.object(kms, "confirm_creation", side_effect=concurrent_creation):
            self.assertIn("changed", self.run_action("create", success=False))
        self.assertFalse(self.writes)
        del self.data[KEY]
        with patch.object(kms, "transit_state", return_value="missing"):
            self.assertIn(
                "verify",
                self.run_action("create", success=False, answer=CONFIRM),
            )
        self.assertEqual(self.writes, [KEY])

    def test_first_enrollment_cannot_recreate_historical_versions(self) -> None:
        del self.data[KEY]
        with patch.object(
            kms,
            "registered_key",
            return_value=("talos-backup", Transit("aes256-gcm96", (1, 2))),
        ):
            self.assertIn(
                "Restore",
                self.run_action("create", success=False, answer=CONFIRM),
            )
        self.assertFalse(self.writes)

    def test_auth_never_bootstraps_a_missing_key_or_mount(self) -> None:
        del self.data[KEY]
        self.run_action("auth", success=False)
        self.data["sys/mounts"].clear()
        self.run_action("auth", success=False)
        self.assertFalse(self.writes)

    def recovery_client(self) -> Mock:
        self.data[POLICY] = {"policy": kms.adapter_policy("talos-backup")}
        self.records = Path(self.enterContext(TemporaryDirectory()))
        subprocess.run(["git", "init", "-q", str(self.records)], check=True)
        self.enterContext(patch.object(kms.trust, "RECORDS", self.records))
        self.enterContext(patch.object(kms.trust.secrets, "require_private_repository"))
        self.wrap = self.enterContext(patch.object(kms.trust.secrets, "wrap_bundle"))
        self.unwrap = self.enterContext(
            patch.object(kms.trust.secrets, "recover_bundle")
        )
        self.check = TransitCheck("talos-backup", 1)
        self.path = self.records / Path(self.check.record.file).name
        self.ciphertext = "vault:v1:Zml4dHVyZQ=="
        self.unwrap.return_value = self.ciphertext.encode()

        def create_record(*args: object, record: Path, **options: object) -> None:
            record.touch(exist_ok=False)

        self.wrap.side_effect = create_record
        root = self.client.return_value
        scoped = Mock()
        self.enterContext(
            patch.object(kms.trust, "issue_batch_token", return_value="batch")
        )

        def client(token: str) -> Mock:
            return scoped if token == "batch" else root

        self.client.side_effect = client
        return scoped.request

    def test_confirm_initial_check_then_reuse_the_saved_ciphertext(self) -> None:
        request = self.recovery_client()
        self.run_action(
            "recovery-enroll", success=False, answer="enroll talos-backup v2\n"
        )
        request.assert_not_called()
        message = kms.check_message(self.check)
        request.side_effect = [
            {"data": {"ciphertext": self.ciphertext}},
            {"data": {"plaintext": message}},
            {"data": {"plaintext": message}},
        ]
        result = self.run_action("recovery-enroll", answer="enroll talos-backup v1\n")
        self.assertIn("CREATED", result)
        self.assertNotIn(self.ciphertext, result)
        self.assertEqual(self.wrap.call_args.args[0], self.ciphertext.encode())
        self.assertEqual(self.wrap.call_args.kwargs["key_id"], self.check.record.key_id)
        self.assertEqual(
            self.unwrap.call_args.kwargs["key_id"], self.check.record.key_id
        )
        self.assertEqual(self.unwrap.call_args.kwargs["record"], self.path)
        self.data[KEY].update(
            keys={"1": 123, "2": 456}, latest_version=2, min_encryption_version=2
        )
        self.assertIn("UNCHANGED", self.run_action("recovery-enroll"))
        self.assertEqual(self.wrap.call_count, 1)
        decrypt = call(
            "POST", "transit/decrypt/talos-backup", {"ciphertext": self.ciphertext}
        )
        self.assertEqual(
            request.call_args_list,
            [
                call(
                    "POST",
                    "transit/encrypt/talos-backup",
                    {"plaintext": message, "key_version": 1},
                ),
                decrypt,
                decrypt,
            ],
        )
        self.assertFalse(self.writes)

    def test_existing_bad_record_stops_before_enrolling_any_missing_version(
        self,
    ) -> None:
        request = self.recovery_client()
        self.path.touch()
        self.data[KEY].update(keys={"1": 123, "2": 456}, latest_version=2)
        with patch.object(
            kms,
            "registered_key",
            return_value=("talos-backup", Transit("aes256-gcm96", (2, 1))),
        ):
            self.unwrap.return_value = b"vault:v2:Zml4dHVyZQ=="
            self.assertIn(
                "Invalid test ciphertext",
                self.run_action("recovery-enroll", success=False),
            )
            request.assert_not_called()
            self.unwrap.return_value = self.ciphertext.encode()
            request.return_value = {"data": {"plaintext": "wrong"}}
            self.assertIn(
                "Decryption check failed",
                self.run_action("recovery-enroll", success=False),
            )
        request.assert_called_once()
        self.wrap.assert_not_called()

    def test_refuse_to_replace_a_missing_record_from_private_history(self) -> None:
        request = self.recovery_client()
        self.path.touch()
        git = [
            "git",
            "-C",
            str(self.records),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
        ]
        subprocess.run([*git, "add", self.path.name], check=True)
        subprocess.run([*git, "commit", "--no-gpg-sign", "-qm", "test"], check=True)
        self.path.unlink()
        self.assertIn(
            "private history", self.run_action("recovery-enroll", success=False)
        )
        request.assert_not_called()
        self.wrap.assert_not_called()

    def test_refuse_broader_grants_missing_key_and_invalid_enrollment_results(
        self,
    ) -> None:
        request = self.recovery_client()
        with patch.dict(self.data[POLICY], policy="broader"):
            self.run_action("recovery-enroll", success=False)
        with patch.dict(self.data[KEY], soft_deleted=True):
            self.run_action("recovery-enroll", success=False)
        request.assert_not_called()
        for value in ("vault:v2:Zml4dHVyZQ==", "vault:v1:bad\n", "vault:v1:", "bad"):
            request.return_value = {"data": {"ciphertext": value}}
            self.run_action(
                "recovery-enroll", success=False, answer="enroll talos-backup v1\n"
            )
        self.wrap.assert_not_called()
        request.side_effect = [
            {"data": {"ciphertext": self.ciphertext}},
            {"data": {"plaintext": kms.check_message(self.check)}},
        ]
        self.unwrap.return_value = b"vault:v1:b3RoZXI="
        self.assertIn(
            "Independent recovery failed",
            self.run_action(
                "recovery-enroll", success=False, answer="enroll talos-backup v1\n"
            ),
        )

    def test_both_operations_reject_an_unusable_key_or_wrong_mount(self) -> None:
        for action in ("auth", "create"):
            for field, value in (
                ("soft_deleted", True),
                ("type", "other"),
                ("min_decryption_version", 2),
                ("keys", None),
            ):
                with (
                    self.subTest(action=action, field=field),
                    patch.dict(self.data[KEY], {field: value}),
                ):
                    self.run_action(action, success=False, answer=CONFIRM)
            with patch.dict(self.data["sys/mounts"], {"transit/": {"type": "kv"}}):
                self.run_action(action, success=False)
        self.data["sys/auth"]["talos-kms/"] = {"type": "jwt"}
        self.run_action("auth", success=False)
        self.assertFalse(self.writes)

    def test_denied_metadata_read_is_never_permission_to_create(self) -> None:
        self.client.return_value.request.side_effect = [
            {"data": self.data["sys/mounts"]},
            openbao.APIError(403),
        ]
        self.assertIn(
            "403",
            self.run_action("create", success=False, answer=CONFIRM),
        )
        self.assertEqual(self.client.return_value.request.call_count, 2)

    def test_auth_stops_if_policy_readback_does_not_match(self) -> None:
        def ignore_policy_write(
            method: str, path: str, payload: dict[str, object] | None = None
        ) -> object:
            if method == "POST" and path == POLICY:
                return None
            return self.request(method, path, payload)

        self.client.return_value.request.side_effect = ignore_policy_write
        self.assertIn("readback", self.run_action("auth", success=False))
        self.assertNotIn(ROLE, self.writes)

    def test_auth_writes_only_adapter_access_then_skips_unchanged_grants(self) -> None:
        self.run_action("auth")
        self.assertEqual(self.writes, ["sys/auth/talos-kms", CONFIG, POLICY, ROLE])
        self.assertEqual(self.data["sys/auth"]["talos-kms/"], {"type": "kubernetes"})
        self.assertEqual(
            self.data[CONFIG], {"kubernetes_host": "https://kubernetes.default.svc:443"}
        )
        self.assertEqual(
            self.data[POLICY]["policy"],
            'path "transit/encrypt/talos-backup" { capabilities = ["update"] }\n'
            'path "transit/decrypt/talos-backup" { capabilities = ["update"] }\n',
        )
        self.assertEqual(
            self.data[ROLE],
            {
                "bound_service_account_names": ["talos-backup"],
                "bound_service_account_namespaces": ["talos-kms"],
                "bound_service_account_namespace_selector": "",
                "audience": "talos-backup",
                "token_policies": ["talos-backup"],
                "token_no_default_policy": True,
                "token_type": "batch",
                "token_ttl": 300,
                "token_max_ttl": 300,
            },
        )
        self.writes.clear()
        self.assertEqual(self.run_action("auth").count("UNCHANGED"), 3)
        self.assertFalse(self.writes)
        self.data[ROLE]["bound_service_account_namespaces"] = ["*"]
        self.run_action("auth")
        self.assertEqual(self.writes, [ROLE])
        self.assertEqual(self.data[KEY], METADATA)
