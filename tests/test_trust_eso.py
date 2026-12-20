"""Verify JWT reader planning, removal boundaries and protected CLI input."""

import json
import subprocess
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

import trust_eso as eso

ISSUER = "https://10.10.0.15:6443"
ROLE = "auth/backup-eso/role/garage-tls"
POLICY = "backup-eso-garage-tls"
SERVER_ROLE = "auth/backup-eso/role/garage-server"
SERVER_POLICY = "backup-eso-garage-server"
CONFIG = "auth/backup-eso/config"


class InventoryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.bao = eso.Bao(["kubectl"], 7, b"fixture-token")
        self.mounts: dict[str, object] = {}
        self.state: dict[str, dict[str, object]] = {}
        self.enterContext(patch.object(self.bao, "run", side_effect=self.query))

    def query(self, *args: str, payload: str = "") -> bytes:
        if args == ("auth", "list", "-format=json"):
            return json.dumps(self.mounts).encode()
        if args == ("list", "-format=json", "auth/backup-eso/role"):
            return json.dumps(
                [
                    key.split("/")[-1]
                    for key in self.state
                    if key.startswith("auth/backup-eso/role/")
                ]
            ).encode()
        if args == ("policy", "list", "-format=json"):
            return json.dumps(
                [
                    "trust-eso-zot",
                    *(key for key in self.state if key.startswith("backup-eso-")),
                ]
            ).encode()
        if args[:2] == ("read", "-format=json"):
            return json.dumps(
                {"data": self.state[args[2].removeprefix("sys/policies/acl/")]}
            ).encode()
        raise AssertionError(f"Unexpected write {args}")

    def installed(self) -> None:
        changes = eso.plan(self.bao, eso.backup.SCOPE, ISSUER)
        self.mounts["backup-eso/"] = {
            "type": "jwt",
            "description": changes[0].args[3].removeprefix("-description="),
        }
        self.state[CONFIG] = json.loads(changes[1].payload)
        for change in changes[2:]:
            if change.args[:2] == ("policy", "write"):
                self.state[change.args[2]] = {"policy": change.payload}
            else:
                self.assertEqual(change.args[0], "write")
                self.state[change.args[1]] = json.loads(change.payload)

    def test_preview_is_read_only_and_exact(self) -> None:
        log = StringIO()
        with redirect_stdout(log):
            eso.reconcile(self.bao)
        self.assertIn("8 planned operations", log.getvalue())
        self.assertNotIn("fixture-token", log.getvalue())
        self.installed()
        self.assertEqual(self.state[CONFIG]["bound_issuer"], ISSUER)
        self.assertEqual(self.state[CONFIG]["jwt_supported_algs"], ["RS256"])
        self.assertEqual(
            self.state[ROLE]["bound_subject"],
            "system:serviceaccount:garage:garage-tls-reader",
        )
        self.assertEqual(self.state[ROLE]["bound_audiences"], [POLICY])
        self.assertEqual(self.state[ROLE]["token_policies"], [POLICY])
        self.assertIs(self.state[ROLE]["token_no_default_policy"], True)
        self.assertEqual(self.state[ROLE]["token_type"], "batch")
        self.assertEqual(self.state[ROLE]["token_ttl"], 300)
        self.assertEqual(
            self.state[POLICY]["policy"],
            "# Managed by homelab for backup-eso/garage-tls\n"
            'path "auth/token/lookup-self" { capabilities = ["read"] }\n'
            'path "workload-kv/data/backup/garage/tls" { capabilities = ["read"] }\n',
        )
        self.assertEqual(eso.plan(self.bao, eso.backup.SCOPE, ISSUER), [])

    def test_existing_tls_installation_only_adds_server_grants(self) -> None:
        self.installed()
        del self.state[SERVER_ROLE], self.state[SERVER_POLICY]
        policy, role = eso.plan(self.bao, eso.backup.SCOPE, ISSUER)
        self.assertEqual(policy.args, ("policy", "write", SERVER_POLICY, "-"))
        self.assertEqual(
            policy.payload,
            "# Managed by homelab for backup-eso/garage-server\n"
            'path "auth/token/lookup-self" { capabilities = ["read"] }\n'
            'path "workload-kv/data/backup/garage/rpc-secret" { capabilities = ["read"] }\n'
            'path "workload-kv/data/backup/garage/admin-token" { capabilities = ["read"] }\n',
        )
        self.assertEqual(role.args, ("write", SERVER_ROLE, "-"))
        binding = json.loads(role.payload)
        self.assertEqual(
            binding["bound_subject"],
            "system:serviceaccount:garage:garage-server-reader",
        )
        self.assertEqual(binding["bound_audiences"], [SERVER_POLICY])
        self.assertEqual(binding["token_policies"], [SERVER_POLICY])

    def test_garage_installation_only_adds_headlamp_tls_access(self) -> None:
        self.installed()
        acl = "backup-eso-headlamp-tls"
        path = "auth/backup-eso/role/headlamp-tls"
        del self.state[acl], self.state[path]
        policy, role = eso.plan(self.bao, eso.backup.SCOPE, ISSUER)
        self.assertEqual(policy.args, ("policy", "write", acl, "-"))
        self.assertEqual(
            policy.payload,
            "# Managed by homelab for backup-eso/headlamp-tls\n"
            'path "auth/token/lookup-self" { capabilities = ["read"] }\n'
            'path "workload-kv/data/backup/headlamp/tls" { capabilities = ["read"] }\n',
        )
        self.assertEqual(role.args, ("write", path, "-"))
        binding = json.loads(role.payload)
        self.assertEqual(
            binding["bound_subject"],
            "system:serviceaccount:headlamp:headlamp-tls-reader",
        )
        self.assertEqual(binding["bound_audiences"], [acl])
        self.assertEqual(binding["token_policies"], [acl])
        self.assertIs(binding["token_no_default_policy"], True)
        self.assertEqual(binding["token_max_ttl"], 300)

    def test_only_owned_grants_removed_in_order(self) -> None:
        self.installed()
        remaining = eso.load_consumers(eso.backup.SCOPE)
        del remaining["garage-tls"]
        with patch.object(eso, "load_consumers", return_value=remaining):
            self.assertEqual(
                [c.args for c in eso.plan(self.bao, eso.backup.SCOPE, ISSUER)],
                [("delete", ROLE), ("policy", "delete", POLICY)],
            )
            self.state[POLICY]["policy"] = "# manually owned"
            with self.assertRaisesRegex(ValueError, "Unmanaged policy"):
                eso.plan(self.bao, eso.backup.SCOPE, ISSUER)

    def test_refuse_unrelated_mount_and_role(self) -> None:
        self.installed()
        self.state[ROLE]["token_policies"] = ["other"]
        with self.assertRaisesRegex(ValueError, "Unmanaged role"):
            eso.plan(self.bao, eso.backup.SCOPE, ISSUER)
        self.mounts["backup-eso/"] = {"type": "jwt", "description": "other"}
        with self.assertRaisesRegex(ValueError, "take over"):
            eso.plan(self.bao, eso.backup.SCOPE, ISSUER)

    def test_mismatch_after_write_fails(self) -> None:
        self.installed()
        self.state[ROLE]["bound_audiences"] = ["other"]

        def ignore_write(*args: str, payload: str = "") -> bytes:
            return b"" if args[0] == "write" else self.query(*args)

        with (
            patch.object(self.bao, "run", side_effect=ignore_write),
            redirect_stdout(StringIO()),
            self.assertRaisesRegex(RuntimeError, "readback"),
        ):
            eso.reconcile(self.bao, bootstrap=lambda: None)

    def test_protected_stdin(self) -> None:
        with patch.object(
            subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"ok")
        ) as run:
            eso.Bao(["kubectl"], 7, b"fixture-token").run(
                "write", CONFIG, "-", payload="{}"
            )
        self.assertNotIn("fixture-token", str(run.call_args.args))
        self.assertEqual(run.call_args.kwargs["input"], b"fixture-token\n{}")
