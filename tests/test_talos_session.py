"""Exercise the shared session resolver with disposable, public clients on tmpfs."""

import base64
import json
import os
import sys
import unittest
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

import backup_talos_install
import cluster_clients as clients
import tofu
import trust_clients
import trust_kms_node_operator as kms
import zfs_key
import zfs_key_install
import zfs_status
from homelab.talos import bootstrap, credentials, session
from test_trust_talos_credentials import fixtures

NOW = datetime(2026, 12, 16, 10, tzinfo=UTC)


def material(role: str, issued: datetime, hours: int) -> tuple[str, str, str]:
    backdate = timedelta(seconds=10) if role == "system:masters" else timedelta()
    ca, crt, key, _ = fixtures(hours, role, now=issued, backdate=backdate)
    return (
        base64.b64encode(ca).decode(),
        base64.b64encode(crt).decode(),
        base64.b64encode(key).decode(),
    )


def talosconfig(cluster: str, issued: datetime = NOW, hours: int = 8) -> bytes:
    ca, crt, key = material("os:admin", issued, hours)
    node = clients.profile_for(cluster).node
    target = {"endpoints": [node], "nodes": [node], "ca": ca, "crt": crt, "key": key}
    return yaml.safe_dump({"context": cluster, "contexts": {cluster: target}}).encode()


def kubeconfig(cluster: str, issued: datetime = NOW, hours: int = 8) -> bytes:
    ca, crt, key = material("system:masters", issued, hours)
    name = f"admin@{cluster}"
    target = {
        "server": clients.profile_for(cluster).endpoint,
        "certificate-authority-data": ca,
    }
    user = {"client-certificate-data": crt, "client-key-data": key}
    return yaml.safe_dump(
        {
            "apiVersion": "v1",
            "kind": "Config",
            "clusters": [{"name": cluster, "cluster": target}],
            "contexts": [
                {
                    "name": name,
                    "context": {
                        "cluster": cluster,
                        "user": name,
                        "namespace": "default",
                    },
                }
            ],
            "current-context": name,
            "users": [{"name": name, "user": user}],
        }
    ).encode()


class SessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory(dir="/dev/shm")))
        self.path = self.root / "session"
        self.path.mkdir(mode=0o700)
        self.enterContext(patch.dict(os.environ, {session.MARKER: str(self.path)}))
        self.clock = self.enterContext(patch.object(session, "datetime"))
        self.clock.now.return_value = NOW
        self.issue = self.enterContext(patch.object(clients, "_issue_talos_client"))
        self.fetch = self.enterContext(
            patch.object(clients.config, "kubernetes_client")
        )
        self.populate("trust")

    def populate(self, cluster: str) -> None:
        for name, value in (
            ("session.json", json.dumps({"cluster": cluster}).encode()),
            ("talosconfig", talosconfig(cluster)),
            ("kubeconfig", kubeconfig(cluster)),
        ):
            target = self.path / name
            target.write_bytes(value)
            target.chmod(0o600)

    def tearDown(self) -> None:
        self.issue.assert_not_called()
        self.fetch.assert_not_called()

    def rejected(self, cluster: str = "trust", message: str = "") -> None:
        for load in (clients.get_talos_client, clients.get_kubeconfig):
            with self.assertRaisesRegex(bootstrap.PreflightError, message) as error:
                load(cluster, self.root)
            self.assertNotIn("sensitive", str(error.exception))

    def test_both_clusters_reuse_their_own_pair_without_recovery(self) -> None:
        for cluster in ("trust", "backup"):
            self.populate(cluster)
            self.assertEqual(
                clients.get_talos_client(cluster, self.root), talosconfig(cluster)
            )
            self.assertEqual(
                clients.get_kubeconfig(cluster, self.root), kubeconfig(cluster)
            )
            self.rejected("backup" if cluster == "trust" else "trust")

    def test_zfs_report_checks_hardware_before_using_session(self) -> None:
        for cluster in ("trust", "backup"):
            self.populate(cluster)
            scope = clients.CLUSTERS / cluster
            (node,) = zfs_status.profile(scope)
            with (
                self.subTest(cluster=cluster),
                patch.object(
                    sys,
                    "argv",
                    ["zfs_status", "--scope", cluster, "--ram-root", str(self.root)],
                ),
                patch.object(bootstrap, "harden"),
                patch.object(bootstrap, "executable", return_value="/talosctl"),
                patch.object(zfs_status.Talos, "check_node_identity") as verify,
                patch.object(zfs_status, "show_report", return_value=0) as show,
            ):
                self.assertEqual(zfs_status.main(), 0)
                verify.assert_called_once_with(node.uuid)
                show.assert_called_once()
                verify.side_effect = ValueError("wrong node")
                self.assertEqual(zfs_status.main(), 1)
                show.assert_called_once()

    def test_key_delivery_rechecks_backup_uuid_without_fetching_a_new_client(
        self,
    ) -> None:
        self.populate("backup")
        with (
            patch.object(bootstrap, "executable", return_value="/talosctl"),
            patch.object(
                bootstrap, "capture_bundle", return_value=b"spec: {uuid: other}"
            ) as query,
        ):
            with self.assertRaisesRegex(bootstrap.PreflightError, "Backup UUID"):
                clients.get_kubeconfig("backup", self.root, recheck_node=True)
            query.return_value = f"spec: {{uuid: {clients.backup.NODE_UUID}}}".encode()
            self.assertEqual(
                clients.get_kubeconfig("backup", self.root, recheck_node=True),
                kubeconfig("backup"),
            )

    def test_zfs_and_kms_keys_still_require_their_own_records(self) -> None:
        key = zfs_key.ZFSKeyRecord(self.root / "zfs.json", "fixture-key-id")
        key.record.touch()
        with (
            patch.object(
                sys,
                "argv",
                [
                    "install",
                    "--scope",
                    "trust",
                    "--kubectl",
                    "/kubectl",
                    "--unwrap",
                    "/unwrap",
                    "--ram-root",
                    str(self.root),
                ],
            ),
            patch.object(bootstrap, "harden"),
            patch.object(bootstrap, "require_private_repository"),
            patch.object(bootstrap, "executable", side_effect=["/kubectl", "/unwrap"]),
            patch.object(zfs_key, "key_for", return_value=key),
            patch.object(zfs_key_install.subprocess, "run"),
            patch.object(
                bootstrap, "hsm_progress_terminal", return_value=nullcontext(7)
            ),
            patch.object(
                bootstrap, "recover_bundle", return_value=bytes(32)
            ) as recover,
        ):
            self.assertEqual(zfs_key_install.main(), 0)
            recover.assert_called_once_with(
                "/unwrap", record=key.record, key_id=key.key_id, stderr=7
            )
        with (
            patch.object(
                kms.secrets, "hsm_progress_terminal", return_value=nullcontext(8)
            ),
            patch.object(
                kms.secrets, "recover_bundle", return_value=bytes(32)
            ) as node_key,
        ):
            kms.recover("/unwrap")
            node_key.assert_called_once_with(
                "/unwrap", record=kms.RECORD, key_id=kms.registration.KEY_ID, stderr=8
            )

    def test_backup_admin_actions_skip_bootstrap_recovery(self) -> None:
        self.populate("backup")
        for action in backup_talos_install.ADMIN_ACTIONS:
            with (
                self.subTest(action=action),
                patch.object(
                    sys,
                    "argv",
                    [
                        "backup",
                        action,
                        "--ram-root",
                        str(self.root),
                        "--talosctl",
                        "/talosctl",
                        "--hsm-tool",
                        "/unused",
                    ],
                ),
                patch.object(bootstrap, "harden"),
                patch.object(bootstrap, "executable", return_value="/talosctl"),
                patch.object(bootstrap, "require_private_repository") as private,
                patch.object(backup_talos_install, "recover_identity") as recover,
                patch.object(
                    backup_talos_install, "check_volumes", return_value=True
                ) as volumes,
                patch.object(backup_talos_install, "run_cluster_action") as run,
            ):
                self.assertEqual(backup_talos_install.main(), 0)
                if action == "status":
                    volumes.assert_called_once_with("/talosctl", talosconfig("backup"))
                else:
                    run.assert_called_once_with(
                        "/talosctl", talosconfig("backup"), action
                    )
                private.assert_not_called()
                recover.assert_not_called()

    def test_tofu_reuses_kubeconfig_and_only_recovers_the_state_key(self) -> None:
        def run(
            command: list[str], *, cwd: Path, env: dict[str, str], check: bool
        ) -> None:
            self.assertTrue(check)
            self.assertNotIn("TF_VAR_cert_manager_cloudflare_token", env)
            self.assertNotIn("stale-token", env.values())
            self.assertNotIn("stale-token", " ".join(command))
            self.assertEqual(
                Path(env["TF_PLUGIN_CACHE_DIR"]),
                self.root / ".cache/tofu-providers/trust",
            )
            if command[1] == "init":
                self.assertFalse((cwd / "kubeconfig").exists())
                return
            self.assertEqual(Path(env["TF_VAR_kubeconfig_path"]), cwd / "kubeconfig")
            self.assertEqual((cwd / "kubeconfig").read_bytes(), kubeconfig("trust"))

        scope = tofu.tofu_key.StateScope("trust", "infrastructure")
        with (
            patch.object(tofu, "ROOT", self.root),
            patch.object(tofu.tofu_key, "ROOT", self.root),
            patch.object(tofu, "state_path", return_value=self.root / "state"),
            patch.object(bootstrap, "executable", return_value="/fixture"),
            patch.object(bootstrap, "require_private_repository"),
            patch.dict(os.environ, TF_VAR_cert_manager_cloudflare_token="stale-token"),
            patch.object(trust_clients, "recover_cloudflare_token") as token,
            patch.object(tofu.tofu_key, "recover", return_value=bytes(32)) as recover,
            patch.object(tofu.tofu_roots, "stage_inputs"),
            patch.object(tofu, "acquire_chart"),
            patch.object(tofu.subprocess, "run", side_effect=run) as invoke,
        ):
            (self.root / "clusters/trust/bin").mkdir(parents=True)
            scope.record.parent.mkdir(parents=True)
            scope.record.touch()
            for action in ("plan", "apply"):
                with self.subTest(action=action):
                    tofu.run(action, self.root, scope=scope)
                    recover.assert_called_once_with("/fixture", scope)
                    token.assert_not_called()
                    self.assertEqual(
                        [call.args[0][1] for call in invoke.call_args_list],
                        ["init", action],
                    )
                    recover.reset_mock()
                    invoke.reset_mock()
        self.assertEqual((self.path / "kubeconfig").read_bytes(), kubeconfig("trust"))

    def test_earlier_certificate_ends_reuse_of_both_clients(self) -> None:
        for name, generate in (
            ("talosconfig", talosconfig),
            ("kubeconfig", kubeconfig),
        ):
            with self.subTest(name=name):
                self.populate("trust")
                issued = NOW - timedelta(hours=1)
                (self.path / name).write_bytes(generate("trust", issued))
                expires = issued + timedelta(hours=8)
                self.clock.now.return_value = expires - timedelta(seconds=1)
                profile = clients.profile_for("trust")
                active = session.resolve(
                    "trust", self.root, profile.node, profile.endpoint
                )
                assert active is not None
                self.assertEqual(active.expires_at, expires)
                self.assertNotIn("client-key-data", repr(active))
                self.clock.now.return_value = expires
                self.rejected(message="expired")

    def test_native_paths_alone_do_not_select_a_session(self) -> None:
        del os.environ[session.MARKER]
        os.environ["KUBECONFIG"] = str(self.path / "kubeconfig")
        os.environ["TALOSCONFIG"] = str(self.path / "talosconfig")
        profile = clients.profile_for("trust")
        self.assertIsNone(
            session.resolve("trust", self.root, profile.node, profile.endpoint)
        )

    def test_explicit_invalid_marker_never_falls_back(self) -> None:
        link = self.root / "link"
        link.symlink_to(self.path)
        for marker in (
            "",
            "session",
            str(link),
            str(self.root / "missing"),
            str(self.root),
        ):
            with (
                self.subTest(marker=marker),
                patch.dict(os.environ, {session.MARKER: marker}),
            ):
                self.rejected()

    def test_directory_permissions_owner_and_mount(self) -> None:
        self.path.chmod(0o750)
        self.rejected()
        self.path.chmod(0o700)
        with patch.object(os, "geteuid", return_value=os.geteuid() + 1):
            self.rejected()
        with patch.object(
            credentials,
            "require_tmpfs",
            side_effect=bootstrap.PreflightError("wrong mount"),
        ):
            self.rejected(message="wrong mount")

    def test_private_regular_files_only(self) -> None:
        for name in ("session.json", "kubeconfig", "talosconfig"):
            target = self.path / name
            target.chmod(0o640)
            self.rejected()
            target.chmod(0o600)
            other = self.root / name
            target.rename(other)
            self.rejected()
            target.symlink_to(other)
            self.rejected()
            target.unlink()
            target.hardlink_to(other)
            self.rejected()
            other.unlink()

    def test_malformed_and_oversized_data_are_rejected_without_printing(self) -> None:
        for name in ("session.json", "talosconfig", "kubeconfig"):
            for invalid in (b"sensitive: [", b"", b"x" * (credentials.MAX_FILE + 1)):
                self.populate("trust")
                (self.path / name).write_bytes(invalid)
                self.rejected()

    def test_identity_authentication_and_lifetime_are_checked_on_every_read(
        self,
    ) -> None:
        for name, generate in (
            ("talosconfig", talosconfig),
            ("kubeconfig", kubeconfig),
        ):
            for bad in (
                generate("backup"),
                generate("trust", NOW + timedelta(minutes=1)),
                generate("trust", NOW - timedelta(hours=20), 24),
                generate("trust")
                .replace(b"10.10.0.10", b"10.10.0.15")
                .replace(b"trust-api.", b"other-api."),
                generate("trust")
                .replace(b"key: ", b"key: sensitive")
                .replace(b"client-key-data: ", b"client-key-data: sensitive"),
            ):
                with self.subTest(name=name):
                    self.populate("trust")
                    (self.path / name).write_bytes(bad)
                    self.rejected()
        self.populate("trust")
        target = self.path / "kubeconfig"
        target.write_bytes(
            target.read_bytes().replace(
                b"client-key-data:", b"exec: {}\n    client-key-data:"
            )
        )
        self.rejected()
