"""Test OpenTofu chart downloads and secret handling."""

import argparse
import hashlib
import json
import shutil
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

import cluster_clients
import tofu
import tofu_roots
import trust_clients
from tofu_key import StateScope


class TofuTests(unittest.TestCase):
    def test_scopes_are_explicit_and_registered(self) -> None:
        parser = argparse.ArgumentParser(exit_on_error=False)
        tofu.tofu_key.add_scope_argument(parser)
        for scope in tofu_roots.PROFILES:
            self.assertIn(scope.cluster, cluster_clients.PROFILES)
            self.assertEqual(parser.parse_args(["--scope", str(scope)]).scope, scope)
        for invalid in ("workload", "../workload", "backup/other", "unknown/workload"):
            with self.assertRaises(argparse.ArgumentError):
                parser.parse_args(["--scope", invalid])

    def test_new_cluster_needs_no_scope_enum_or_trust_defaults(self) -> None:
        scope = StateScope.parse("lab-east/workload")
        self.assertEqual(scope.directory, "tofu-workload")
        self.assertEqual(scope.key_id, "homelab/v1/lab-east/opentofu/state/workload/r1")
        self.assertEqual(scope.record.name, "lab-east-opentofu-workload-state-r1.json")
        with self.assertRaisesRegex(ValueError, "No OpenTofu profile"):
            tofu_roots.profile_for(scope)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "clusters/lab-east/tofu-workload"
            config.mkdir(parents=True)
            (config / ".terraform.lock.hcl").touch()
            (config / "backend.tf").write_text("fixture")
            profile = tofu_roots.RootProfile((), ())
            with (
                patch.object(tofu_roots, "ROOT", root),
                patch.dict(tofu_roots.PROFILES, {scope: profile}),
            ):
                tofu_roots.stage_inputs(scope, root)
            self.assertEqual((root / "backend.tf").read_text(), "fixture")

    def test_backup_stages_shared_pins_and_its_own_charts(self) -> None:
        scope = StateScope("backup", "infrastructure")
        with TemporaryDirectory() as directory:
            work = Path(directory)
            tofu_roots.stage_inputs(scope, work)
            for name in ("metallb.json", "zfs-localpv.json", "external-secrets.json"):
                self.assertEqual(
                    (work / name).read_bytes(),
                    (tofu_roots.SHARED_PINS / name).read_bytes(),
                )
            values = yaml.safe_load((work / "external-secrets-values.yaml").read_text())
            self.assertTrue(values["installCRDs"])
            self.assertIs(values["rbac"]["serviceAccountTokenCreate"], False)
            for feature in (
                "ClusterExternalSecret",
                "ClusterStore",
                "ClusterGenerator",
                "ClusterPushSecret",
                "PushSecret",
            ):
                self.assertIs(values[f"process{feature}"], False)
                crd = "ClusterSecretStore" if feature == "ClusterStore" else feature
                self.assertIs(values["crds"][f"create{crd}"], False)
            self.assertIn("backup-cp1", (work / "zfs-localpv-values.yaml").read_text())
            self.assertTrue((work / "backup-metallb-config/Chart.yaml").is_file())
            self.assertFalse((work / "trust-metallb-config").exists())

    def test_backup_workload_stages_its_own_root_and_key(self) -> None:
        scope = StateScope("backup", "workload")
        self.assertEqual(scope.key_id, "homelab/v1/backup/opentofu/state/workload/r1")
        self.assertEqual(scope.record.name, "backup-opentofu-workload-state-r1.json")
        manifest = json.loads((tofu.ROOT / "secrets/manifest.json").read_text())
        self.assertIn(
            {
                "key_id": scope.key_id,
                "root_key": "golden-1",
                "file": f"wrapped/{scope.record.name}",
            },
            manifest["records"],
        )
        with TemporaryDirectory() as directory:
            work = Path(directory)
            tofu_roots.stage_inputs(scope, work)
            for name in (
                "backend.tf",
                "namespaces.tf",
                "openbao-readers.tf",
                "garage.tf",
                "headlamp.tf",
                "terraform.tf",
                "providers.tf",
                "variables.tf",
                ".terraform.lock.hcl",
            ):
                self.assertEqual(
                    (work / name).read_bytes(),
                    (tofu.ROOT / "clusters/backup/tofu-workload" / name).read_bytes(),
                )
            self.assertTrue((work / "garage/Chart.yaml").is_file())
            self.assertTrue((work / "garage/templates/tls.yaml").is_file())
            tls = (work / "garage/templates/tls.yaml").read_text()
            self.assertNotIn("OpenBao declaration:", tls)
            self.assertIn("key: backup/garage/tls", tls)
            self.assertIn("# Read both halves", tls)
            server = (work / "garage/templates/server-secrets.yaml").read_text()
            self.assertNotIn("OpenBao declaration:", server)
            resources = list(yaml.safe_load_all(server))
            self.assertEqual(len(resources), 2)
            for entry, key in (
                ("rpc-secret", "rpcSecret"),
                ("admin-token", "adminToken"),
            ):
                name = f"garage-{entry}"
                (resource,) = [r for r in resources if r["metadata"]["name"] == name]
                self.assertEqual(resource["kind"], "ExternalSecret")
                spec = resource["spec"]
                self.assertEqual(
                    spec["secretStoreRef"],
                    {"name": "garage-server", "kind": "SecretStore"},
                )
                self.assertEqual(spec["target"]["name"], name)
                self.assertEqual(
                    spec["data"],
                    [
                        {
                            "secretKey": key,
                            "remoteRef": {
                                "key": f"backup/garage/{entry}",
                                "property": "value",
                            },
                        }
                    ],
                )
                self.assertNotIn("dataFrom", spec)
            self.assertTrue((work / "openbao-readers/Chart.yaml").is_file())
            self.assertTrue((work / "openbao-readers/templates/readers.yaml").is_file())
            self.assertEqual(
                json.loads((work / "openbao-readers.generated.json").read_text()),
                {
                    "garage": {
                        "garage-tls": {
                            "serviceAccount": "garage-tls-reader",
                            "mount": "backup-eso",
                            "audience": "backup-eso-garage-tls",
                        },
                        "garage-server": {
                            "serviceAccount": "garage-server-reader",
                            "mount": "backup-eso",
                            "audience": "backup-eso-garage-server",
                        },
                    },
                    "headlamp": {
                        "headlamp-tls": {
                            "serviceAccount": "headlamp-tls-reader",
                            "mount": "backup-eso",
                            "audience": "backup-eso-headlamp-tls",
                        },
                    },
                },
            )
            self.assertFalse((work / "external-secrets.tf").exists())
            self.assertFalse((work / "certificate-publishers.generated.json").exists())

    def test_trust_declaration_references_stay_out_of_helm_values(self) -> None:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            tofu_roots.stage_inputs(StateScope("trust", "workload"), work)
            values = (work / "zot-values.yaml").read_text()
            self.assertNotIn("OpenBao declaration:", values)
            self.assertIn("key: trust/zot/publisher-verifier", values)
            kms = json.loads((work / "talos-kms.json").read_text())
            self.assertEqual(
                set(kms["clusters"]["backup"]), {"hostname", "serviceIP", "nodes"}
            )
            publisher = json.loads(
                (work / "certificate-publishers.generated.json").read_text()
            )
            self.assertEqual(
                publisher["cert-backup-garage"],
                {
                    "remoteKey": "backup/garage/tls",
                    "dnsNames": ["s3.k8s-aux.simlun.se", "garage.k8s-aux.simlun.se"],
                },
            )
            self.assertEqual(
                publisher["cert-backup-headlamp"],
                {
                    "remoteKey": "backup/headlamp/tls",
                    "dnsNames": ["headlamp-backup.k8s-aux.simlun.se"],
                },
            )

    def test_readers_group_by_namespace_across_clusters(self) -> None:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            cluster = work / "lab-east"
            (cluster / "openbao").mkdir(parents=True)
            entries = [
                {
                    "namespace": ns,
                    "name": name,
                    "read": [
                        {
                            "path": f"lab-east/{ns}/{name}",
                            "declaredIn": f"secrets/openbao/workload-kv/lab-east/{ns}/{name}.yaml",
                        }
                    ],
                }
                for ns, name in (("app", "tls"), ("app", "rpc"), ("other", "api"))
            ]
            (cluster / "openbao/consumers.json").write_text(
                json.dumps({"consumers": entries})
            )
            tofu_roots.stage_openbao_readers(cluster, cluster / "tofu-workload", work)
            self.assertEqual(
                json.loads((work / "openbao-readers.generated.json").read_text()),
                {
                    "app": {
                        "tls": {
                            "serviceAccount": "tls-reader",
                            "mount": "lab-east-eso",
                            "audience": "lab-east-eso-tls",
                        },
                        "rpc": {
                            "serviceAccount": "rpc-reader",
                            "mount": "lab-east-eso",
                            "audience": "lab-east-eso-rpc",
                        },
                    },
                    "other": {
                        "api": {
                            "serviceAccount": "api-reader",
                            "mount": "lab-east-eso",
                            "audience": "lab-east-eso-api",
                        }
                    },
                },
            )

    def test_shared_cert_manager_pin_keeps_acme_on_trust(self) -> None:
        with TemporaryDirectory() as directory:
            trust = Path(directory) / "trust"
            backup = Path(directory) / "backup"
            for root in (trust, backup):
                root.mkdir()
                tofu_roots.stage_inputs(StateScope(root.name, "infrastructure"), root)
                self.assertEqual(
                    (root / "cert-manager.json").read_bytes(),
                    (tofu_roots.SHARED_PINS / "cert-manager.json").read_bytes(),
                )
                values = yaml.safe_load((root / "cert-manager-values.yaml").read_text())
                self.assertEqual(values["crds"], {"enabled": True, "keep": True})
                self.assertEqual((root / "trust-acme-issuers").exists(), root == trust)
                config = (root / "cert-manager.tf").read_text()
                self.assertEqual(
                    "cert_manager_cloudflare_token" in config, root == trust
                )
                if root == backup:
                    self.assertEqual(
                        values["extraArgs"],
                        [
                            "--controllers=*,-orders,-challenges,-certificaterequests-issuer-acme,-certificatesigningrequests-issuer-acme"
                        ],
                    )
                else:
                    self.assertNotIn("extraArgs", values)

    def test_metrics_server_uses_shared_pin_and_local_certificate(self) -> None:
        for cluster in ("trust", "backup"):
            with self.subTest(cluster=cluster), TemporaryDirectory() as directory:
                root = Path(directory)
                tofu_roots.stage_inputs(StateScope(cluster, "infrastructure"), root)
                self.assertEqual(
                    (root / "metrics-server.json").read_bytes(),
                    (tofu_roots.SHARED_PINS / "metrics-server.json").read_bytes(),
                )
                values = yaml.safe_load(
                    (root / "metrics-server-values.yaml").read_text()
                )
                self.assertEqual(values["tls"]["type"], "cert-manager")
                self.assertIs(values["apiService"]["insecureSkipTLSVerify"], False)
                self.assertIsNone(values["resources"]["requests"])
                self.assertEqual(values["args"], ["--kubelet-insecure-tls"])
                config = (root / "metrics-server.tf").read_text()
                self.assertIn("depends_on = [helm_release.cert_manager]", config)
                self.assertIn(
                    'file("${path.module}/metrics-server-values.yaml")', config
                )
                self.assertIn(
                    "v${local.metrics_server.app_version}@${local.metrics_server.image_digest}",
                    config,
                )

    def test_only_trust_infrastructure_loads_cert_manager_credentials(self) -> None:
        for scope in tofu_roots.PROFILES:
            profile = tofu_roots.PROFILES[scope]
            needs_token = scope == StateScope("trust", "infrastructure")
            self.assertEqual(profile.check_credentials is not None, needs_token)
            self.assertEqual(profile.load_environment is not None, needs_token)

    def test_backup_state_key_matches_manifest_and_uses_its_own_state_file(
        self,
    ) -> None:
        backup = StateScope("backup", "infrastructure")
        trust = StateScope("trust", "infrastructure")
        manifest = json.loads((tofu.ROOT / "secrets/manifest.json").read_text())
        self.assertIn(
            {
                "key_id": backup.key_id,
                "root_key": "golden-1",
                "file": f"wrapped/{backup.record.name}",
            },
            manifest["records"],
        )
        with (
            TemporaryDirectory() as directory,
            patch.object(tofu, "STATE_REPO", Path(directory)),
            patch.object(tofu.subprocess, "run") as run,
        ):
            run.side_effect = (
                tofu.subprocess.CompletedProcess([], 0, stdout=directory),
                tofu.subprocess.CompletedProcess([], 1),
            ) * 2
            self.assertEqual(
                tofu.state_path(backup).name, "backup-infrastructure.tfstate"
            )
            self.assertEqual(
                tofu.state_path(trust).name, "trust-infrastructure.tfstate"
            )
        with (
            patch.object(tofu.tofu_key.secrets, "require_pipe"),
            patch(
                "sys.stdin",
                StringIO(json.dumps({"external_data": {"key_id": trust.key_id}})),
            ),
            redirect_stdout(StringIO()),
            self.assertRaisesRegex(
                ValueError, "Unexpected OpenTofu state key metadata"
            ),
        ):
            tofu.tofu_key.provide(Path("/unused.sock"), backup)

    def test_archive_cache_links_across_roots_and_names(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.enterContext(patch.object(tofu, "ROOT", root))
            cache = root / ".cache/helm"
            first, second = root / "first", root / "second"
            first.mkdir()
            second.mkdir()
            data = b"chart"
            pin = {
                "version": "1.0.0",
                "repository": "https://example.test",
                "archive": "openbao",
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            (first / "openbao.json").write_text(json.dumps(pin))
            alias = second / "openbao-restore.json"
            alias.write_text(json.dumps(pin))
            with patch("tofu.urllib.request.urlopen", return_value=BytesIO(data)):
                tofu.acquire_chart(first, "openbao")
            with patch("tofu.urllib.request.urlopen") as warm:
                tofu.acquire_chart(second, "openbao-restore")
                warm.assert_not_called()
            original = first / "openbao-1.0.0.tgz"
            restore = second / "openbao-restore-1.0.0.tgz"
            self.assertEqual(original.readlink(), cache / pin["sha256"])
            self.assertEqual(restore.readlink(), original.readlink())
            self.assertEqual(restore.read_bytes(), data)
            original.unlink()
            (cache / pin["sha256"]).write_bytes(b"bad")
            with patch("tofu.urllib.request.urlopen", return_value=BytesIO(data)):
                tofu.acquire_chart(first, "openbao")
            self.assertEqual((cache / pin["sha256"]).read_bytes(), data)
            updated = b"updated"
            pin["sha256"] = hashlib.sha256(updated).hexdigest()
            alias.write_text(json.dumps(pin))
            for clear in (False, True):
                restore.unlink()
                if clear:
                    shutil.rmtree(cache.parent)
                with patch(
                    "tofu.urllib.request.urlopen", return_value=BytesIO(updated)
                ) as fetch:
                    tofu.acquire_chart(second, "openbao-restore")
                    fetch.assert_called_once()
                self.assertEqual(restore.readlink(), cache / pin["sha256"])
                self.assertEqual(restore.read_bytes(), updated)

    def test_concurrent_misses_publish_a_complete_archive(self) -> None:
        data = b"concurrent"
        digest = hashlib.sha256(data).hexdigest()
        ready = threading.Barrier(2)

        def download(*_args: object, **_kwargs: object) -> BytesIO:
            ready.wait(timeout=5)
            return BytesIO(data)

        with (
            TemporaryDirectory() as directory,
            patch("tofu.urllib.request.urlopen", side_effect=download),
        ):
            cache = Path(directory)
            with ThreadPoolExecutor(2) as pool:
                futures = [
                    pool.submit(
                        tofu.helm.verified_download,
                        cache,
                        "https://example.test/chart",
                        digest,
                        len(data),
                    )
                    for _ in range(2)
                ]
                for future in futures:
                    self.assertEqual(future.result(), (cache / digest, data))
            self.assertEqual(list(cache.iterdir()), [cache / digest])
            self.assertEqual((cache / digest).read_bytes(), data)

    def test_cache_size_limit_and_symlink_checks(self) -> None:
        data = b"oversized"
        digest = hashlib.sha256(data).hexdigest()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.enterContext(patch.object(tofu, "ROOT", root))
            cache = tofu.cache_directory("helm")
            with (
                patch("tofu.urllib.request.urlopen", return_value=BytesIO(data)),
                self.assertRaises(ValueError),
            ):
                tofu.helm.verified_download(
                    cache, "https://example.test/chart", digest, len(data) - 1
                )
            self.assertEqual(list(cache.iterdir()), [])
            (root / ".cache/tofu-providers").symlink_to(root)
            with self.assertRaisesRegex(ValueError, "symlink"):
                tofu.cache_directory("tofu-providers", "backup")

    def test_oci_chart_verifies_manifest_and_layer(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(tofu, "ROOT", Path(directory.name)))
        repository = "oci://registry.example/charts/test"
        archive = b"valid chart bytes"
        digest = f"sha256:{hashlib.sha256(archive).hexdigest()}"
        manifest = json.dumps(
            {
                "schemaVersion": 2,
                "config": {"mediaType": tofu.HELM_CONFIG},
                "layers": [
                    {"mediaType": "application/vnd.cncf.helm.chart.provenance.v1.prov"},
                    {
                        "mediaType": tofu.HELM_CHART,
                        "digest": digest,
                        "size": len(archive),
                    },
                ],
            }
        ).encode()
        manifest_digest = f"sha256:{hashlib.sha256(manifest).hexdigest()}"
        cache = Path(directory.name) / ".cache/helm"
        layer = cache / digest.removeprefix("sha256:")
        with patch(
            "tofu.urllib.request.urlopen",
            side_effect=(BytesIO(manifest), BytesIO(archive)),
        ) as fetch:
            self.assertEqual(tofu.fetch_oci_chart(repository, manifest_digest), layer)
            self.assertEqual(
                fetch.call_args_list[0].args[0].full_url,
                f"https://registry.example/v2/charts/test/manifests/{manifest_digest}",
            )
            self.assertEqual(
                fetch.call_args_list[1].args[0],
                f"https://registry.example/v2/charts/test/blobs/{digest}",
            )

        work = Path(directory.name)
        (work / "test.json").write_text(
            json.dumps(
                {
                    "version": "1.0.0",
                    "repository": repository,
                    "manifest_digest": manifest_digest,
                }
            )
        )
        with patch("tofu.urllib.request.urlopen") as warm:
            tofu.acquire_chart(work, "test")
            warm.assert_not_called()
        link = work / "test-1.0.0.tgz"
        self.assertEqual(link.readlink(), layer)
        self.assertEqual(link.read_bytes(), archive)
        (cache / manifest_digest[7:]).write_bytes(b"corrupt")
        layer.write_bytes(b"corrupt")
        with patch(
            "tofu.urllib.request.urlopen", return_value=BytesIO(manifest + b" ")
        ) as fetch:
            with self.assertRaisesRegex(ValueError, "manifest digest or size mismatch"):
                tofu.fetch_oci_chart(repository, manifest_digest)
            fetch.assert_called_once()

        with patch(
            "tofu.urllib.request.urlopen",
            side_effect=(BytesIO(manifest), BytesIO(b"wrong chart bytes")),
        ):
            with self.assertRaisesRegex(ValueError, "content digest or size mismatch"):
                tofu.fetch_oci_chart(repository, manifest_digest)

    def test_key_session_reuses_one_recovery_for_multiple_provider_requests(
        self,
    ) -> None:
        key = bytes(range(32))
        scope = StateScope("trust", "infrastructure")
        with (
            TemporaryDirectory() as directory,
            patch.object(
                tofu.bootstrap,
                "executable",
                return_value="/disposable/homelab-unwrap",
            ),
            patch.object(tofu.tofu_key, "recover", return_value=key) as recover,
        ):
            address = Path(directory) / "key.sock"
            try:
                with tofu.key_session(address, scope):
                    for _ in range(4):
                        self.assertEqual(tofu.tofu_key.read_session_key(address), key)
            except PermissionError:
                if address.exists():
                    raise
                self.skipTest("This environment forbids local Unix sockets")
            recover.assert_called_once_with("/disposable/homelab-unwrap", scope)
            with self.assertRaises(ConnectionRefusedError):
                tofu.tofu_key.read_session_key(address)

    def test_workload_key_provider_rejects_infrastructure_state_metadata(self) -> None:
        key_provider = tofu.tofu_key
        infrastructure_metadata = {
            "external_data": {
                "key_id": "homelab/v1/trust/opentofu/state/infrastructure/r1"
            }
        }
        workload_metadata = {
            "external_data": {"key_id": "homelab/v1/trust/opentofu/state/workload/r1"}
        }
        address = Path("/disposable/key.sock")
        scope = StateScope("trust", "workload")

        with (
            patch.object(key_provider.secrets, "require_pipe"),
            patch.object(
                key_provider, "read_session_key", return_value=bytes(32)
            ) as read,
            patch("sys.stdin", StringIO(json.dumps(infrastructure_metadata))),
            redirect_stdout(StringIO()),
        ):
            with self.assertRaisesRegex(
                ValueError, "Unexpected OpenTofu state key metadata"
            ):
                key_provider.provide(address, scope)
            read.assert_not_called()

        with (
            patch.object(key_provider.secrets, "require_pipe"),
            patch.object(
                key_provider, "read_session_key", return_value=bytes(32)
            ) as read,
            patch("sys.stdin", StringIO(json.dumps(workload_metadata))),
            redirect_stdout(StringIO()) as output,
        ):
            key_provider.provide(address, scope)
            read.assert_called_once_with(address)
        response = json.loads(output.getvalue().splitlines()[1])
        self.assertEqual(response["meta"], workload_metadata)
        self.assertEqual(
            response["keys"]["encryption_key"], response["keys"]["decryption_key"]
        )

    def test_cert_manager_token_recovery_uses_dedicated_record(self) -> None:
        with (
            patch.object(
                trust_clients.secrets,
                "executable",
                return_value="/disposable/homelab-unwrap",
            ),
            patch.object(
                trust_clients.secrets,
                "hsm_progress_terminal",
                return_value=nullcontext(2),
            ),
            patch.object(
                trust_clients.secrets,
                "recover_bundle",
                side_effect=(b"disposable-token", b"malformed\nrecord"),
            ) as recover,
        ):
            self.assertEqual(
                trust_clients.recover_cloudflare_token(), "disposable-token"
            )
            recover.assert_called_once_with(
                "/disposable/homelab-unwrap",
                record=tofu.ROOT / "secrets/wrapped/trust-cert-manager-cloudflare.json",
                key_id="homelab/v1/trust/cert-manager/dns-api/cloudflare/r1",
                stderr=2,
            )
            with self.assertRaises(trust_clients.secrets.PreflightError):
                trust_clients.recover_cloudflare_token()
