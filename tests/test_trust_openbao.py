"""Protect the staged OpenBao credential transport from regressions."""

import io
import json
import os
import sys
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

import trust_openbao
import trust_openbao_inventory
from homelab import openbao, openbao_inventory


class TrustOpenBaoTests(unittest.TestCase):
    def test_bootstrap_preserves_policies_without_repository_links(self) -> None:
        script = trust_openbao.trust_clients.SCOPE / "openbao/bootstrap.sh"
        args = trust_openbao.workload_policy_args()
        with patch.object(trust_openbao.subprocess, "run") as run:
            trust_openbao.configure_auth(["kubectl"], 7, b"fixture", script, *args)
        command = run.call_args.args[0]
        text = command[command.index("-ec") + 1]
        self.assertNotIn("OpenBao declaration:", text)
        self.assertNotIn("trust/*", text)
        self.assertNotIn("fixture", " ".join(command))
        self.assertEqual(run.call_args.kwargs["input"], b"fixture\n")
        self.assertEqual(command[-len(args) :], args)
        check, seed = args[:2]
        self.assertIn(
            'path "transit/keys/talos-backup" { capabilities = ["read"] }', check
        )
        self.assertIn(
            'path "workload-kv/metadata/backup/garage/tls" { capabilities = ["read"] }',
            check,
        )
        self.assertNotIn("workload-kv/data/", check)
        self.assertNotIn("backup/garage/tls", seed)
        self.assertNotIn("transit/", seed)
        self.assertIn(
            'path "workload-kv/data/trust/zot/publisher-password" { capabilities = ["create", "read"] }',
            seed,
        )
        self.assertIn(
            'path "workload-kv/data/trust/zot/publisher-verifier" { capabilities = ["create"] }',
            seed,
        )
        self.assertIn(
            'path "workload-kv/data/trust/zot/publisher-verifier" { capabilities = ["read"] }',
            text,
        )

    def test_invalid_declarations_stop_bootstrap_before_authorization(self) -> None:
        with (
            patch.object(sys, "argv", ["trust_openbao.py", "secrets-bootstrap"]),
            patch.object(trust_openbao.secrets, "harden"),
            patch.object(trust_openbao.os, "umask"),
            patch.object(trust_openbao, "load_inventory", side_effect=ValueError),
            patch.object(trust_openbao.cluster_clients, "get_kubeconfig") as kube,
            patch.object(trust_openbao, "bootstrap_token") as token,
            patch.object(trust_openbao, "configure_auth") as apply,
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(trust_openbao.main(), 1)
        kube.assert_not_called()
        token.assert_not_called()
        apply.assert_not_called()

    def test_inventory_authorization_mints_only_the_requested_five_minute_policy(
        self,
    ) -> None:
        helpers = trust_openbao.secrets
        for action in ("check", "seed"):
            with (
                self.subTest(action=action),
                patch.object(sys, "argv", ["trust_openbao_inventory.py", action]),
                patch.object(helpers, "harden"),
                patch.object(helpers, "require_private_repository"),
                patch.object(helpers, "executable", return_value="homelab-unwrap"),
                patch.object(
                    helpers, "hsm_progress_terminal", return_value=nullcontext(7)
                ),
                patch.object(
                    helpers, "recover_bundle", return_value=b"root-fixture"
                ) as recover,
                patch.object(openbao, "Client") as client,
                patch.object(
                    trust_openbao_inventory, "populate", return_value=True
                ) as populate,
                redirect_stderr(io.StringIO()),
            ):
                root, scoped = Mock(), Mock()
                client.side_effect = [root, scoped]
                root.request.return_value = {"auth": {"client_token": "scoped-fixture"}}
                self.assertEqual(trust_openbao_inventory.main(), 0)
                recover.assert_called_once()
                self.assertEqual(
                    [call.args[0] for call in client.call_args_list],
                    ["root-fixture", "scoped-fixture"],
                )
                root.request.assert_called_once_with(
                    "POST",
                    "auth/token/create",
                    {
                        "policies": [f"trust-workload-{action}"],
                        "type": "batch",
                        "ttl": "5m",
                        "no_default_policy": True,
                    },
                )
                self.assertIs(populate.call_args.args[0], scoped)
                self.assertEqual(populate.call_args.kwargs["seed"], action == "seed")

    def test_malformed_version_cannot_authorize_creation(self) -> None:
        client = Mock(spec=openbao.Client)
        for version in (False, True, 0.0, "0"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                client.request.return_value = {"data": {"current_version": version}}
                openbao_inventory.state(client, "other/service/key")

    def test_ui_token_is_piped_with_root_policy_and_one_hour_expiry(self) -> None:
        helpers = trust_openbao.secrets
        output = io.StringIO()
        with (
            patch.object(sys, "argv", ["trust_openbao_inventory.py", "ui-token"]),
            patch.object(helpers, "harden"),
            patch.object(helpers, "require_pipe") as pipe,
            patch.object(helpers, "require_private_repository"),
            patch.object(helpers, "executable", return_value="homelab-unwrap"),
            patch.object(helpers, "hsm_progress_terminal", return_value=nullcontext(7)),
            patch.object(helpers, "recover_bundle", return_value=b"root-fixture"),
            patch.object(openbao, "Client") as client,
            redirect_stdout(output),
        ):
            client.return_value.request.return_value = {
                "auth": {"client_token": "ui-fixture"}
            }
            self.assertEqual(trust_openbao_inventory.main(), 0)
        pipe.assert_called_once_with()
        client.assert_called_once_with("root-fixture")
        client.return_value.request.assert_called_once_with(
            "POST",
            "auth/token/create",
            {
                "policies": ["root"],
                "type": "service",
                "ttl": "1h",
                "explicit_max_ttl": "1h",
                "renewable": False,
                "no_default_policy": True,
            },
        )
        self.assertEqual(output.getvalue(), "ui-fixture\n")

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
                patch.object(sys, "argv", ["trust_openbao_inventory.py", "seed"]),
                patch.object(trust_openbao.secrets, "harden"),
                patch.object(
                    trust_openbao_inventory,
                    "operator_token",
                    return_value="fixture-token",
                ) as token,
                patch.object(
                    trust_openbao_inventory,
                    "inventory",
                    return_value={"trust/demo": "generate"},
                ),
                patch.object(
                    trust_openbao_inventory.random,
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
                self.assertEqual(trust_openbao_inventory.main(), exit_code)
                token.assert_called_once_with("trust-workload-seed")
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
                self.assertEqual(
                    output.getvalue(), "" if exit_code else "trust/demo: present\n"
                )
                self.assertEqual(
                    errors.getvalue(),
                    f"OpenBao request failed with HTTP {status}\n" if exit_code else "",
                )

    @patch("homelab.openbao.HTTPSConnection")
    def test_denied_metadata_read_never_triggers_a_write(self, connect: Mock) -> None:
        connection = connect.return_value
        connection.getresponse.return_value.status = 403
        with self.assertRaises(openbao.APIError) as caught:
            trust_openbao_inventory.populate(
                openbao.Client("fixture-token"), {"trust/demo": "generate"}, seed=True
            )
        self.assertEqual(caught.exception.status, 403)
        connection.request.assert_called_once()
        self.assertEqual(connection.request.call_args.args[0], "GET")

    def test_restart_is_a_cli_action(self) -> None:
        with (
            patch.object(sys, "argv", ["trust_openbao.py", "restart"]),
            patch.object(trust_openbao.secrets, "harden"),
            patch.object(trust_openbao.secrets, "executable", return_value="kubectl"),
            patch.object(trust_openbao.os, "umask"),
            patch.object(
                trust_openbao.cluster_clients, "get_kubeconfig", return_value=b"config"
            ),
            patch.object(
                trust_openbao.config,
                "memory_file",
                return_value=nullcontext(7),
            ),
            patch.object(trust_openbao, "restart") as restart,
        ):
            self.assertEqual(trust_openbao.main(), 0)
        restart.assert_called_once_with(
            ["kubectl", "--kubeconfig", "/proc/self/fd/7"], 7
        )

    def test_status_passes_only_status_arguments_to_bao(self) -> None:
        output = b'{"type":"shamir","initialized":true,"sealed":false}'
        with patch.object(
            trust_openbao.subprocess,
            "run",
            return_value=CompletedProcess(["kubectl"], 0, output),
        ) as run:
            self.assertEqual(trust_openbao.status(["kubectl"], 7, ()), (True, False))
        self.assertEqual(
            run.call_args.args[0],
            ["kubectl", "--", "bao", "status", "-format=json", "-non-interactive"],
        )

    def test_restart_waits_for_replacement_container_without_readiness(self) -> None:
        annotations = {"openbao.hashicorp.com/config-checksum": "checksum"}
        statefulset = {
            "metadata": {"generation": 2},
            "status": {"observedGeneration": 2, "updateRevision": "revision"},
            "spec": {"template": {"metadata": {"annotations": annotations}}},
        }
        metadata = {
            "uid": "old",
            "labels": {"controller-revision-hash": "revision"},
            "annotations": annotations,
        }
        running: dict[str, str] = {}
        pod = {
            "metadata": metadata,
            "status": {
                "containerStatuses": [
                    {"name": "openbao", "ready": False, "state": {"running": running}}
                ]
            },
        }
        old = json.dumps(pod).encode()
        metadata["uid"] = "replacement"
        responses: list[CompletedProcess[bytes]] = [
            CompletedProcess(["kubectl"], 0, json.dumps(statefulset).encode()),
            CompletedProcess(["kubectl"], 0, old),
            CompletedProcess(["kubectl"], 0, b""),
            CompletedProcess(["kubectl"], 0, old),
            CompletedProcess(["kubectl"], 0, json.dumps(pod).encode()),
        ]
        with (
            patch.object(trust_openbao.subprocess, "run", side_effect=responses) as run,
            patch.object(trust_openbao.time, "sleep"),
        ):
            trust_openbao.restart(["kubectl"], 7)

        delete = run.call_args_list[2]
        self.assertEqual(
            delete.args[0],
            [
                "kubectl",
                "delete",
                "--raw",
                "/api/v1/namespaces/openbao/pods/openbao-0",
                "-f",
                "-",
            ],
        )
        self.assertEqual(
            json.loads(delete.kwargs["input"])["preconditions"], {"uid": "old"}
        )
        self.assertEqual(run.call_count, 5)

    def test_parse_valid_single_share(self) -> None:
        response = json.dumps(
            {
                "unseal_keys_b64": ["YQ=="],
                "unseal_shares": 1,
                "unseal_threshold": 1,
                "root_token": "disposable-token",
            }
        ).encode()
        self.assertEqual(
            trust_openbao.parse_initialization(response),
            (b"YQ==", b"disposable-token"),
        )
        with self.assertRaises(ValueError):
            trust_openbao.parse_initialization(response.replace(b'"YQ=="', b'"!"'))

    def test_unseal_share_uses_json_stdin(self) -> None:
        with (
            patch.dict(os.environ, {"HOMELAB_ADMIN_SESSION": "/session"}),
            patch.object(
                trust_openbao, "status", side_effect=((True, True), (True, False))
            ),
            patch.object(
                trust_openbao.secrets, "recover_bundle", return_value=b"YQ=="
            ) as recover,
            patch.object(trust_openbao.subprocess, "run") as run,
        ):
            trust_openbao.unseal(["kubectl", "exec"], 7, "/bin/homelab-unwrap", 8)
        record, key_id = trust_openbao.UNSEAL
        recover.assert_called_once_with(
            "/bin/homelab-unwrap", record=record, key_id=key_id, stderr=8
        )
        args = run.call_args.args[0]
        self.assertEqual(args[:6], ["kubectl", "exec", "-i", "--", "bao", "write"])
        self.assertEqual(args[-2:], ["sys/unseal", "-"])
        self.assertIn("-tls-skip-verify=false", args)
        self.assertNotIn("-non-interactive", args)
        self.assertNotIn("YQ==", args)
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), {"key": "YQ=="})

    def test_refuse_initialization_when_either_record_exists(self) -> None:
        with (
            patch.object(trust_openbao.os.path, "lexists", return_value=True),
            patch.object(trust_openbao, "status") as status,
        ):
            with self.assertRaisesRegex(ValueError, "already exists"):
                trust_openbao.initialize(["kubectl", "exec"], 7, "wrap", "unwrap", 8)
            status.assert_not_called()
