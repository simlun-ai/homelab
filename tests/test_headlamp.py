"""Check Headlamp viewer access without issuing a real token."""

import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

import cluster_clients as clients
import login_token
import tofu_roots
from tofu_key import StateScope


class HeadlampValues(unittest.TestCase):
    def test_trust_keeps_its_tls_service_and_viewer(self) -> None:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            tofu_roots.stage_inputs(StateScope("trust", "workload"), work)
            self.assertEqual(
                (work / "headlamp.json").read_bytes(),
                (tofu_roots.SHARED_PINS / "headlamp.json").read_bytes(),
            )
            values = yaml.safe_load((work / "headlamp-values.yaml").read_text())
        self.assertIs(values["config"]["unsafeUseServiceAccountToken"], False)
        self.assertIs(values["clusterRoleBinding"]["create"], False)
        cert, service, *viewer = values["extraManifests"]
        self.assertIn("headlamp-trust.k8s-aux.simlun.se", cert)
        self.assertIn("10.10.0.203", service)
        self.assertEqual(len(viewer), 4)
        self.assertNotIn("${", "".join(viewer))
        self.assertIn("name: trust-headlamp-viewer", viewer[1])

    def test_backup_uses_traefik_and_the_published_certificate(self) -> None:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            tofu_roots.stage_inputs(StateScope("backup", "workload"), work)
            self.assertEqual(
                (work / "headlamp.json").read_bytes(),
                (tofu_roots.SHARED_PINS / "headlamp.json").read_bytes(),
            )
            values = yaml.safe_load((work / "headlamp-values.yaml").read_text())
        self.assertEqual(
            values["config"],
            {"sessionTTL": 3600, "unsafeUseServiceAccountToken": False},
        )
        self.assertIs(values["clusterRoleBinding"]["create"], False)
        self.assertEqual(values["service"], {"type": "ClusterIP", "port": 80})
        ingress = values["ingress"]
        host = "headlamp-backup.k8s-aux.simlun.se"
        self.assertIs(ingress["enabled"], True)
        self.assertEqual(ingress["ingressClassName"], "traefik")
        self.assertEqual(
            ingress["annotations"],
            {
                "traefik.ingress.kubernetes.io/router.entrypoints": "websecure",
                "traefik.ingress.kubernetes.io/router.tls": "true",
            },
        )
        self.assertEqual(
            ingress["hosts"],
            [{"host": host, "paths": [{"path": "/", "type": "Prefix"}]}],
        )
        self.assertEqual(
            ingress["tls"], [{"hosts": [host], "secretName": "headlamp-tls"}]
        )
        external, *viewer = values["extraManifests"]
        self.assertEqual(len(viewer), 4)
        self.assertIn("name: backup-headlamp-viewer", viewer[1])
        self.assertNotIn("OpenBao declaration:", external)
        item = yaml.safe_load(external)
        self.assertEqual(item["kind"], "ExternalSecret")
        spec = item["spec"]
        self.assertEqual(
            spec["secretStoreRef"], {"name": "headlamp-tls", "kind": "SecretStore"}
        )
        self.assertEqual(
            spec["dataFrom"], [{"extract": {"key": "backup/headlamp/tls"}}]
        )
        self.assertEqual(spec["target"]["name"], "headlamp-tls")
        template = spec["target"]["template"]
        self.assertEqual(template["type"], "kubernetes.io/tls")
        self.assertEqual(
            template["data"],
            {
                "tls.crt": '{{ `{{ index . "tls.crt" }}` }}',
                "tls.key": '{{ `{{ index . "tls.key" }}` }}',
            },
        )

    def test_viewer_grants_are_scoped_for_other_clusters(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "values.yaml"
            path.write_text("extraManifests:\n  - ${headlamp_viewer}\n")
            tofu_roots.stage_headlamp_viewer(StateScope("lab-east", "workload"), path)
            items = yaml.safe_load(path.read_text())["extraManifests"]
        account, view, nodes, binding = map(yaml.safe_load, items)
        self.assertEqual(account["kind"], "ServiceAccount")
        self.assertEqual(account["metadata"]["name"], "headlamp-viewer")
        self.assertIs(account["automountServiceAccountToken"], False)
        role = "lab-east-headlamp-node-viewer"
        self.assertEqual(nodes["metadata"]["name"], role)
        self.assertEqual(
            nodes["rules"],
            [
                {
                    "apiGroups": [""],
                    "resources": ["nodes"],
                    "verbs": ["get", "list", "watch"],
                },
                {
                    "apiGroups": ["metrics.k8s.io"],
                    "resources": ["nodes"],
                    "verbs": ["get", "list"],
                },
            ],
        )
        for item, name in ((view, "view"), (binding, role)):
            self.assertEqual(item["kind"], "ClusterRoleBinding")
            self.assertEqual(item["roleRef"]["name"], name)
            self.assertEqual(
                item["subjects"],
                [
                    {
                        "kind": "ServiceAccount",
                        "name": "headlamp-viewer",
                        "namespace": "{{ .Release.Namespace }}",
                    }
                ],
            )

    def test_viewer_entry_required_exactly_once(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "values.yaml"
            for count in (0, 2):
                path.write_text(
                    "extraManifests:\n" + "  - ${headlamp_viewer}\n" * count
                )
                with self.assertRaisesRegex(ValueError, "viewer entry"):
                    tofu_roots.stage_headlamp_viewer(
                        StateScope("trust", "workload"), path
                    )


class HeadlampLogin(unittest.TestCase):
    def test_cluster_make_targets_check_pins_and_pass_scope(self) -> None:
        for cluster in ("trust", "backup"):
            command = subprocess.check_output(
                [
                    "make",
                    "-n",
                    "-C",
                    clients.CLUSTERS / cluster,
                    "headlamp-login-token",
                ],
                text=True,
            )
            self.assertIn("check --tool talosctl", command)
            self.assertIn("check --tool kubectl", command)
            self.assertIn("/scripts/login_token.py", command)
            self.assertIn("--service headlamp", command)
            self.assertIn(f'--scope "{cluster}"', command)

    def test_scoped_login_streams_only_the_viewer_token(self) -> None:
        def load(cluster: str, root: Path) -> bytes:
            print("credential progress")
            return cluster.encode()

        with TemporaryDirectory() as directory:
            root = Path(directory)
            for cluster in ("trust", "backup"):
                binary = root / cluster / "bin/kubectl"
                binary.parent.mkdir(parents=True)
                binary.write_text(
                    "#!/bin/sh\nset -eu\n"
                    'test "$1" = --kubeconfig\n'
                    f'test "$(cat "$2")" = "{cluster}"\n'
                    "shift 2\n"
                    'test "$*" = "-n headlamp create token headlamp-viewer --duration=1h"\n'
                    "echo fixture-token\n"
                )
                binary.chmod(0o700)
                read, write = os.pipe()
                with (
                    os.fdopen(read, "rb") as result,
                    os.fdopen(write, "w") as pipe,
                    redirect_stdout(pipe),
                    redirect_stderr(StringIO()) as progress,
                    patch.object(
                        sys,
                        "argv",
                        ["login_token", "--service", "headlamp", "--scope", cluster],
                    ),
                    patch.object(clients, "CLUSTERS", root),
                    patch.object(clients, "get_kubeconfig", side_effect=load),
                    patch.object(clients.bootstrap, "harden") as harden,
                ):
                    self.assertEqual(login_token.main(), 0)
                    harden.assert_called_once()
                    self.assertIn("credential progress", progress.getvalue())
                    pipe.close()
                    self.assertEqual(result.read(), b"fixture-token\n")

    def test_non_pipe_stops_before_authentication(self) -> None:
        with (
            open(os.devnull, "w") as output,
            redirect_stdout(output),
            redirect_stderr(StringIO()),
            patch.object(
                sys,
                "argv",
                ["login_token", "--service", "headlamp", "--scope", "trust"],
            ),
            patch.object(clients, "get_kubeconfig") as recover,
        ):
            self.assertEqual(login_token.main(), 1)
            recover.assert_not_called()
