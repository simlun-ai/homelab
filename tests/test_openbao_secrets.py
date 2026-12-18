"""Rehearse the operator commands against disposable OpenBao entries."""

import io
import json
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from unittest.mock import Mock, patch

import openbao_secrets as cli
import trust_openbao
from homelab import openbao
from homelab import openbao_inventory as kv
from homelab.secret_inventory import (
    Declaration,
    Generate,
    Inventory,
    Transit,
    load_inventory,
)

PASSWORD = "trust/zot/publisher-password"
VERIFIER = "trust/zot/publisher-verifier"
TLS = "backup/garage/tls"
TRANSIT = "transit/keys/talos-backup"
VALUE = "fixture_" + "X" * 35


class DisposableBao(openbao.Client):
    """Only implement the expected reads and create-only KV writes."""

    def __init__(self) -> None:
        self.values: dict[str, dict[str, str]] = {}
        self.versions: dict[str, int] = {}
        self.removed: dict[str, str] = {}
        self.calls: list[tuple[str, str]] = []
        self.errors: dict[str, Exception] = {}
        self.transit: dict[str, object] = {
            "name": "talos-backup",
            "type": "aes256-gcm96",
            "latest_version": 1,
            "min_available_version": 0,
            "min_decryption_version": 1,
            "keys": {"1": 123},
            "soft_deleted": False,
        }

    def put(self, key: str, **fields: str) -> None:
        self.values[key] = fields
        self.versions[key] = self.versions.get(key, 0) + 1

    def request(
        self, method: str, path: str, payload: dict[str, object] | None = None
    ) -> object:
        self.calls.append((method, path))
        if path in self.errors:
            raise self.errors[path]
        if method == "GET" and path == TRANSIT:
            return {"data": self.transit}
        mount, operation, key = path.split("/", 2)
        if mount != "workload-kv":
            raise AssertionError(path)
        if method == "POST" and operation == "data":
            if key in self.values:
                raise openbao.APIError(400)
            match payload:
                case {"options": {"cas": 0}, "data": {"value": str() as value}}:
                    self.put(key, value=value)
                case {"options": {"cas": 0}, "data": {"htpasswd": str() as verifier}}:
                    self.put(key, htpasswd=verifier)
                case _:
                    raise AssertionError("Expected a create-only write")
            return {"data": {"version": self.versions[key]}}
        if method != "GET" or payload is not None:
            raise AssertionError((method, path))
        if key not in self.values:
            raise openbao.APIError(404)
        if operation == "metadata":
            version = self.versions[key]
            state = {
                "destroyed": self.removed.get(key) == "destroyed",
                "deletion_time": "yesterday"
                if self.removed.get(key) == "deleted"
                else "",
            }
            return {
                "data": {"current_version": version, "versions": {str(version): state}}
            }
        if operation == "data" and key == PASSWORD:
            return {"data": {"data": self.values[key]}}
        raise AssertionError(path)


class OpenBaoSecretTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bao = DisposableBao()
        declared = load_inventory().openbao
        paths = (
            f"workload-kv/{PASSWORD}",
            f"workload-kv/{VERIFIER}",
            f"workload-kv/{TLS}",
            "transit/talos-backup",
        )
        self.inventory = Inventory(
            (), {path: entry for path, entry in declared.items() if path in paths}
        )
        self.enterContext(
            patch.object(cli, "load_inventory", return_value=self.inventory)
        )
        self.enterContext(patch.object(trust_openbao.secrets, "harden"))
        self.token = self.enterContext(
            patch.object(trust_openbao, "operator_token", return_value="token-fixture")
        )
        self.client = self.enterContext(
            patch.object(openbao, "Client", return_value=self.bao)
        )

    def action(self, action: str, *, success: bool = True) -> str:
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = cli.main([action])
        text = output.getvalue()
        self.assertEqual(code, 0 if success else 1, text)
        self.token.assert_called_with(f"trust-workload-{action}")
        self.client.assert_called_with("token-fixture")
        for sensitive in ("token-fixture", "sensitive-fixture", VALUE, "$2"):
            self.assertNotIn(sensitive, text)
        return text

    def test_validation_precedes_authorization(self) -> None:
        output = io.StringIO()
        with (
            patch.object(
                cli, "load_inventory", side_effect=ValueError("sensitive-fixture")
            ),
            redirect_stderr(output),
        ):
            self.assertEqual(cli.main(["seed"]), 1)
        self.token.assert_not_called()
        self.client.assert_not_called()
        self.assertIn("make -C secrets validate", output.getvalue())
        self.assertNotIn("sensitive-fixture", output.getvalue())

    def test_check_only_reads_metadata_and_reports_missing_entries(self) -> None:
        self.bao.put(PASSWORD, value=VALUE)
        self.bao.put(TLS, material="sensitive-fixture")
        text = self.action("check", success=False)
        self.assertIn(f"MISSING    workload-kv/{VERIFIER}", text)
        self.assertIn("existing password", text)
        self.assertEqual(text.count("PRESENT"), 3)
        self.assertCountEqual(
            self.bao.calls,
            [
                ("GET", TRANSIT),
                *(("GET", kv.metadata_path(key)) for key in (PASSWORD, VERIFIER, TLS)),
            ],
        )
        self.bao.put(VERIFIER, htpasswd="sensitive-fixture")
        self.assertEqual(self.action("check").count("PRESENT"), 4)

    def test_external_entries_require_attention_but_seed_never_touches_them(
        self,
    ) -> None:
        self.bao.put(PASSWORD, value=VALUE)
        self.bao.put(VERIFIER, htpasswd="sensitive-fixture")
        self.bao.errors[TRANSIT] = openbao.APIError(404)
        text = self.action("check", success=False)
        self.assertIn("MISSING    transit/talos-backup", text)
        self.assertIn("certificate issuance", text)
        self.bao.calls.clear()
        self.assertEqual(self.action("seed").count("EXTERNAL"), 2)
        self.assertEqual(
            self.bao.calls,
            [("GET", kv.metadata_path(key)) for key in (PASSWORD, VERIFIER)],
        )

    def test_mismatched_deleted_or_incomplete_transit_key_fails_check(self) -> None:
        self.bao.put(PASSWORD, value=VALUE)
        self.bao.put(VERIFIER, htpasswd="sensitive-fixture")
        self.bao.put(TLS, material="sensitive-fixture")
        for field, value in (
            ("name", "other"),
            ("type", "other"),
            ("latest_version", 2),
            ("soft_deleted", True),
        ):
            with (
                self.subTest(field=field),
                patch.dict(self.bao.transit, {field: value}),
            ):
                self.assertIn(
                    "RECOVER    transit/talos-backup",
                    self.action("check", success=False),
                )

    def test_check_requires_historical_versions_even_after_rotation(self) -> None:
        for key in (PASSWORD, VERIFIER, TLS):
            self.bao.put(key, value="sensitive-fixture")
        self.bao.transit.update(
            latest_version=2, keys={"1": 123, "2": 456}, min_encryption_version=2
        )
        self.assertIn("PRESENT    transit/talos-backup", self.action("check"))
        for field, value in (
            ("keys", {"2": 456}),
            ("min_available_version", 2),
            ("min_decryption_version", 2),
        ):
            with (
                self.subTest(field=field),
                patch.dict(self.bao.transit, {field: value}),
            ):
                self.assertIn(
                    "RECOVER    transit/talos-backup",
                    self.action("check", success=False),
                )
        self.assertTrue(all(method == "GET" for method, _ in self.bao.calls))

    def test_check_rejects_malformed_transit_version_limits(self) -> None:
        for field in ("min_available_version", "min_decryption_version"):
            for value in (None, False, -1, "1", 1.0):
                with (
                    self.subTest(field=field, value=value),
                    patch.dict(self.bao.transit, {field: value}),
                ):
                    self.assertIn(
                        "ERROR      transit/talos-backup",
                        self.action("check", success=False),
                    )

    @unittest.skipUnless(
        shutil.which("htpasswd"), "Install htpasswd with make -C secrets tools"
    )
    def test_repeat_seed_preserves_zot_values_and_versions_without_work(self) -> None:
        text = self.action("seed")
        self.assertIn("2 created, 0 unchanged, 2 externally managed", text)
        password = self.bao.values[PASSWORD]["value"]
        verifier = self.bao.values[VERIFIER]["htpasswd"]
        self.assertRegex(password, r"^[A-Za-z0-9_-]{43}$")
        self.assertRegex(verifier, r"^publisher:\$2[aby]\$12\$[./A-Za-z0-9]{53}\n\Z")
        self.assertNotIn(password, text)
        self.assertEqual(self.bao.versions, {PASSWORD: 1, VERIFIER: 1})
        before = deepcopy((self.bao.values, self.bao.versions))
        self.bao.calls.clear()
        with (
            patch.object(kv.secrets, "token_urlsafe") as random,
            patch.object(kv.secrets, "token_hex") as hex_random,
            patch.object(kv, "verifier") as hash_password,
        ):
            text = self.action("seed")
        self.assertIn("0 created, 2 unchanged, 2 externally managed", text)
        random.assert_not_called()
        hex_random.assert_not_called()
        hash_password.assert_not_called()
        self.assertEqual((self.bao.values, self.bao.versions), before)
        self.assertEqual(
            self.bao.calls,
            [("GET", kv.metadata_path(key)) for key in (PASSWORD, VERIFIER)],
        )

    def test_generated_hex_value_uses_the_declared_size_and_cluster(self) -> None:
        self.inventory.openbao.clear()
        self.inventory.openbao["workload-kv/pi/service/key"] = Declaration(
            "Example", Generate("hex", 16), "snapshot", ("consumer",)
        )
        text = self.action("seed")
        value = self.bao.values["pi/service/key"]["value"]
        self.assertRegex(value, r"^[0-9a-f]{32}$")
        self.assertNotIn(value, text)
        self.assertIn("1 unchanged", self.action("seed"))

    def test_garage_rollout_seeds_only_the_two_new_entries_once(self) -> None:
        declared = load_inventory().openbao
        rpc, admin = "backup/garage/rpc-secret", "backup/garage/admin-token"
        for key in (rpc, admin):
            path = f"workload-kv/{key}"
            self.inventory.openbao[path] = declared[path]
        for key in (PASSWORD, VERIFIER, TLS):
            self.bao.put(key, value="sensitive-fixture")
        missing = self.action("check", success=False)
        for key in (rpc, admin):
            self.assertIn(f"MISSING    workload-kv/{key}", missing)
        text = self.action("seed")
        self.assertIn("2 created, 2 unchanged, 2 externally managed", text)
        self.assertRegex(self.bao.values[rpc]["value"], r"^[0-9a-f]{64}$")
        self.assertRegex(self.bao.values[admin]["value"], r"^[A-Za-z0-9_-]{43}$")
        for key in (rpc, admin):
            self.assertNotIn(self.bao.values[key]["value"], text)
        self.assertEqual(self.action("check").count("PRESENT"), 6)
        before = deepcopy((self.bao.values, self.bao.versions))
        with patch.object(kv, "candidate") as generate:
            self.assertIn(
                "0 created, 4 unchanged, 2 externally managed", self.action("seed")
            )
        generate.assert_not_called()
        self.assertEqual((self.bao.values, self.bao.versions), before)

    def test_interrupted_seed_resumes_from_stored_password(self) -> None:
        self.bao.errors[kv.data_path(VERIFIER)] = TimeoutError("sensitive-fixture")
        with patch.object(
            kv, "verifier", return_value="sensitive-fixture"
        ) as hash_password:
            text = self.action("seed", success=False)
            self.assertIn(f"ERROR      workload-kv/{VERIFIER}", text)
            self.assertIn("make -C secrets check", text)
            value = self.bao.values[PASSWORD]["value"]
            self.assertNotIn(value, text)
            self.bao.errors.clear()
            self.assertIn("1 created, 1 unchanged", self.action("seed"))
            hash_password.assert_called_with(value, "publisher", 12)
        self.assertEqual(self.bao.versions, {PASSWORD: 1, VERIFIER: 1})

    def test_concurrent_seed_derives_from_the_winning_password(self) -> None:
        def lose_race(size: int) -> str:
            self.assertEqual(size, 32)
            self.bao.put(PASSWORD, value=VALUE)
            return "sensitive-fixture"

        with (
            patch.object(kv.secrets, "token_urlsafe", side_effect=lose_race),
            patch.object(
                kv, "verifier", return_value="sensitive-fixture"
            ) as hash_password,
        ):
            self.assertIn("1 created, 1 unchanged", self.action("seed"))
        hash_password.assert_called_once_with(VALUE, "publisher", 12)
        self.assertEqual(self.bao.versions, {PASSWORD: 1, VERIFIER: 1})

    def test_surviving_verifier_or_deleted_version_blocks_all_creations(self) -> None:
        for key, state in (
            (VERIFIER, "present"),
            (VERIFIER, "destroyed"),
            (PASSWORD, "deleted"),
        ):
            with (
                self.subTest(key=key, state=state),
                patch.object(kv, "candidate") as generate,
            ):
                self.bao.values.clear()
                self.bao.versions.clear()
                self.bao.removed.clear()
                self.bao.put(key, value="sensitive-fixture")
                self.bao.removed[key] = state
                self.assertIn(
                    f"RECOVER    workload-kv/{PASSWORD}",
                    self.action("check", success=False),
                )
                text = self.action("seed", success=False)
                self.assertIn("No entries written", text)
                generate.assert_not_called()

    def test_denied_metadata_read_stops_before_generation(self) -> None:
        self.bao.errors[kv.metadata_path(VERIFIER)] = openbao.APIError(403)
        with patch.object(kv, "candidate") as generate:
            text = self.action("seed", success=False)
        self.assertIn(f"workload-kv/{VERIFIER} (HTTP 403)", text)
        generate.assert_not_called()
        self.assertFalse(self.bao.values)

    def test_zero_version_with_history_cannot_authorize_creation(self) -> None:
        metadata = {"current_version": 0, "versions": {"1": {"destroyed": True}}}
        with (
            patch.object(self.bao, "request", return_value={"data": metadata}) as read,
            patch.object(kv, "candidate") as generate,
        ):
            text = self.action("seed", success=False)
        read.assert_called_once_with("GET", kv.metadata_path(PASSWORD))
        generate.assert_not_called()
        self.assertIn(f"ERROR      workload-kv/{PASSWORD}", text)

    def test_invalid_or_unreadable_source_cannot_create_verifier(self) -> None:
        self.bao.put(PASSWORD, value="sensitive-fixture")
        with patch.object(kv, "verifier") as hash_password:
            self.action("seed", success=False)
            self.bao.errors[kv.data_path(PASSWORD)] = openbao.APIError(403)
            self.assertIn("HTTP 403", self.action("seed", success=False))
        hash_password.assert_not_called()
        self.assertNotIn(VERIFIER, self.bao.values)

    def test_htpasswd_receives_only_stdin_and_respects_username_and_cost(self) -> None:
        fake_hash = "reader.example:$2y$06$" + "a" * 53
        with (
            patch.object(kv.shutil, "which", return_value="/usr/bin/htpasswd"),
            patch.object(
                kv.subprocess,
                "run",
                return_value=Mock(stdout=(fake_hash + "\n\n").encode()),
            ) as command,
        ):
            self.assertEqual(kv.verifier(VALUE, "reader.example", 6), fake_hash + "\n")
        self.assertEqual(
            command.call_args.args[0],
            ["/usr/bin/htpasswd", "-niB", "-C", "6", "reader.example"],
        )
        self.assertEqual(command.call_args.kwargs["input"], VALUE.encode() + b"\n")
        self.assertTrue(command.call_args.kwargs["capture_output"])


class OpenBaoInventoryHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        entry = Declaration(
            "Example", Generate("base64url", 32), "snapshot", ("consumer",)
        )
        self.inventory = Inventory((), {"workload-kv/trust/demo": entry})

    def test_malformed_version_cannot_authorize_creation(self) -> None:
        client = Mock(spec=openbao.Client)
        for version in (False, True, 0.0, "0"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                client.request.return_value = {"data": {"current_version": version}}
                kv.state(client, "other/service/key")

    def test_check_uses_every_declared_transit_version(self) -> None:
        client = DisposableBao()
        client.transit["keys"] = {"1": 123, "3": 456, "4": 789}
        for latest, required, expected in (
            (4, (1, 3), "present"),
            (4, (1, 2), "recover"),
            (3, (1, 4), "recover"),
        ):
            with self.subTest(latest=latest, required=required):
                client.transit["latest_version"] = latest
                spec = Transit("aes256-gcm96", required)
                self.assertEqual(
                    kv.transit_state(client, "talos-backup", spec), expected
                )

    def test_seed_only_accepts_a_conflict_if_metadata_confirms_creation(self) -> None:
        present = Mock(status=200)
        present.read.return_value = (
            b'{"data":{"current_version":1,"versions":'
            b'{"1":{"destroyed":false,"deletion_time":""}}}}'
        )
        for status, reread, exit_code in (
            (400, present, 0),
            (403, present, 0),
            (400, Mock(status=404), 1),
            (403, Mock(status=404), 1),
        ):
            output, errors = io.StringIO(), io.StringIO()
            with (
                self.subTest(status=status, reread=reread.status),
                patch.object(
                    kv.secrets,
                    "token_urlsafe",
                    return_value="fixture-value",
                ),
                patch.object(openbao, "HTTPSConnection") as connect,
                redirect_stdout(output),
                redirect_stderr(errors),
            ):
                connection = connect.return_value
                connection.getresponse.side_effect = [
                    Mock(status=404),
                    Mock(status=status),
                    reread,
                ]
                client = openbao.Client("fixture-token")
                self.assertEqual(cli.run(client, self.inventory, seed=True), exit_code)
                get, post, recheck = connection.request.call_args_list
                self.assertEqual(
                    get.args[:3], ("GET", "/v1/workload-kv/metadata/trust/demo", None)
                )
                self.assertEqual(recheck, get)
                self.assertEqual(
                    post.args[:2], ("POST", "/v1/workload-kv/data/trust/demo")
                )
                self.assertEqual(
                    json.loads(post.args[2]),
                    {"options": {"cas": 0}, "data": {"value": "fixture-value"}},
                )
                self.assertEqual(post.args[3]["X-Vault-Token"], "fixture-token")
                self.assertNotIn("fixture-value", output.getvalue() + errors.getvalue())
                if exit_code:
                    self.assertIn(f"HTTP {status}", errors.getvalue())
                    self.assertEqual(output.getvalue(), "")
                else:
                    self.assertIn(
                        "UNCHANGED  workload-kv/trust/demo", output.getvalue()
                    )
                    self.assertEqual(errors.getvalue(), "")

    @patch("homelab.openbao.HTTPSConnection")
    def test_denied_metadata_read_never_triggers_a_write(self, connect: Mock) -> None:
        connection = connect.return_value
        connection.getresponse.return_value.status = 403
        with redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(
                cli.run(openbao.Client("fixture-token"), self.inventory, seed=True), 1
            )
        self.assertIn("HTTP 403", errors.getvalue())
        connection.request.assert_called_once()
        self.assertEqual(connection.request.call_args.args[0], "GET")
