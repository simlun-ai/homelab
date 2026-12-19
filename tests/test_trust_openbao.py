"""Protect the staged OpenBao credential transport from regressions."""

import io
import json
import os
import sys
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

import openbao_secrets
import trust_openbao
import trust_openbao_credentials as credentials
from homelab import openbao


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
        for service in ("garage", "headlamp"):
            key = f"backup/{service}/tls"
            self.assertIn(
                f'path "workload-kv/metadata/{key}" {{ capabilities = ["read"] }}',
                check,
            )
            self.assertNotIn(key, seed)
            self.assertEqual(args[args.index(f"cert-backup-{service}") + 1], key)
        self.assertNotIn("workload-kv/data/", check)
        for entry in ("rpc-secret", "admin-token"):
            metadata = f'path "workload-kv/metadata/backup/garage/{entry}" {{ capabilities = ["read"] }}'
            self.assertIn(metadata, check)
            self.assertIn(metadata, seed)
            self.assertIn(
                f'path "workload-kv/data/backup/garage/{entry}" {{ capabilities = ["create"] }}',
                seed,
            )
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
                patch.object(openbao_secrets, "run", return_value=0) as run,
                redirect_stderr(io.StringIO()),
            ):
                root, scoped = Mock(), Mock()
                client.side_effect = [root, scoped]
                root.request.return_value = {"auth": {"client_token": "scoped-fixture"}}
                self.assertEqual(openbao_secrets.main([action]), 0)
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
                self.assertIs(run.call_args.args[0], scoped)
                self.assertEqual(run.call_args.kwargs["seed"], action == "seed")

    def test_credentials_require_a_pipe_before_authorization(self) -> None:
        for action in ("ui-token", "zot-publisher"):
            with (
                self.subTest(action=action),
                patch.object(trust_openbao.secrets, "harden"),
                patch.object(
                    trust_openbao.secrets, "require_pipe", side_effect=ValueError
                ),
                patch.object(trust_openbao, "operator_token") as token,
                redirect_stdout(io.StringIO()) as output,
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(credentials.main([action]), 1)
                token.assert_not_called()
                self.assertEqual(output.getvalue(), "")

    def test_ui_token_is_piped_with_root_policy_and_one_hour_expiry(self) -> None:
        helpers = trust_openbao.secrets
        output = io.StringIO()
        with (
            patch.object(credentials, "load_inventory") as inventory,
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
            self.assertEqual(credentials.main(["ui-token"]), 0)
        inventory.assert_not_called()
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

    def test_zot_publisher_reads_only_the_declared_password(self) -> None:
        password = "fixture_" + "X" * 35
        with (
            patch.object(trust_openbao.secrets, "harden"),
            patch.object(trust_openbao.secrets, "require_pipe") as pipe,
            patch.object(
                trust_openbao, "operator_token", return_value="scoped-fixture"
            ) as token,
            patch.object(openbao, "Client") as client,
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as errors,
        ):
            client.return_value.request.return_value = {
                "data": {"data": {"value": password}}
            }
            self.assertEqual(credentials.main(["zot-publisher"]), 0)
        pipe.assert_called_once_with()
        token.assert_called_once_with("trust-zot-publisher")
        client.assert_called_once_with("scoped-fixture")
        client.return_value.request.assert_called_once_with(
            "GET", "workload-kv/data/trust/zot/publisher-password"
        )
        self.assertEqual(output.getvalue(), password + "\n")
        self.assertEqual(errors.getvalue(), "")

    def test_zot_publisher_rejects_missing_declaration_before_authorization(
        self,
    ) -> None:
        with (
            patch.object(trust_openbao.secrets, "harden"),
            patch.object(trust_openbao.secrets, "require_pipe"),
            patch.object(credentials, "load_inventory") as inventory,
            patch.object(trust_openbao, "operator_token") as token,
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()),
        ):
            inventory.return_value.openbao = {}
            self.assertEqual(credentials.main(["zot-publisher"]), 1)
        token.assert_not_called()
        self.assertEqual(output.getvalue(), "")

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
