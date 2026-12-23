"""Render the Backup chart with the pinned Helm binary from the helpers stage."""

import os
import subprocess
import tomllib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from tofu_key import StateScope
from tofu_roots import stage_inputs


@unittest.skipUnless(
    os.environ.get("TEST_HELM"), "Run the helpers Bake target for Helm"
)
class GarageChartTests(unittest.TestCase):
    def setUp(self) -> None:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            stage_inputs(StateScope("backup", "workload"), work)
            chart = work / "garage"
            self.assertNotIn(
                "OpenBao declaration:",
                (chart / "templates/statefulset.yaml").read_text(),
            )
            rendered = subprocess.check_output(
                [
                    os.environ["TEST_HELM"],
                    "template",
                    "garage",
                    str(chart),
                    "--namespace",
                    "garage",
                    "--set",
                    "metaClaim=test-meta,dataClaim=test-data",
                ],
            )
        self.resources = {
            (item["kind"], item["metadata"]["name"]): item
            for item in yaml.safe_load_all(rendered)
        }
        self.server = self.resources["StatefulSet", "garage"]["spec"]
        self.pod = self.server["template"]["spec"]
        (self.container,) = self.pod["containers"]

    def test_single_node_server(self) -> None:
        self.assertCountEqual(
            (kind for kind, _ in self.resources),
            ["ExternalSecret"] * 3
            + ["ConfigMap", "StatefulSet"]
            + ["Service"] * 3
            + ["Ingress"] * 2,
        )
        self.assertEqual(self.server["replicas"], 1)
        self.assertNotIn("volumeClaimTemplates", self.server)
        template = self.server["template"]
        self.assertRegex(
            template["metadata"]["annotations"]["checksum/config"], r"^[0-9a-f]{64}$"
        )
        self.assertIs(self.pod["automountServiceAccountToken"], False)
        for field in ("runAsUser", "runAsGroup", "fsGroup"):
            self.assertEqual(self.pod["securityContext"][field], 1000)
        container = self.container
        self.assertRegex(
            container["image"],
            r"^docker\.io/dxflrs/garage:v2\.6\.0@sha256:[a-f0-9]{64}$",
        )
        self.assertEqual(container["command"], ["/garage", "server", "--single-node"])
        self.assertEqual(
            container["readinessProbe"]["exec"]["command"],
            ["/garage", "health", "--quiet"],
        )
        self.assertEqual(
            container["ports"],
            [
                {"name": "s3", "containerPort": 3900},
                {"name": "admin", "containerPort": 3903},
            ],
        )

    def test_config_uses_the_supplied_claims(self) -> None:
        volumes = {v["name"]: v for v in self.pod["volumes"]}
        mounts = {m["name"]: m["mountPath"] for m in self.container["volumeMounts"]}
        self.assertEqual(mounts["config"], "/etc/garage.toml")
        config_map = self.resources["ConfigMap", volumes["config"]["configMap"]["name"]]
        config = tomllib.loads(config_map["data"]["garage.toml"])
        for volume, field in (("meta", "metadata_dir"), ("data", "data_dir")):
            claim = volumes[volume]["persistentVolumeClaim"]["claimName"]
            self.assertEqual(claim, f"test-{volume}")
            self.assertEqual(mounts[volume], f"/mnt/{volume}")
            self.assertEqual(config[field], mounts[volume])
        self.assertEqual(config["replication_factor"], 1)
        self.assertEqual(config["db_engine"], "lmdb")
        self.assertIs(config["metadata_fsync"], True)
        self.assertIs(config["data_fsync"], True)
        self.assertNotIn("rpc_secret", config)
        self.assertEqual(config["rpc_bind_addr"], "127.0.0.1:3901")
        self.assertEqual(
            config["admin"],
            {"api_bind_addr": "0.0.0.0:3903", "metrics_require_token": True},
        )
        self.assertEqual(
            config["s3_api"], {"api_bind_addr": "0.0.0.0:3900", "s3_region": "garage"}
        )

    def test_only_server_secrets_are_injected(self) -> None:
        env = {v["name"]: v["valueFrom"]["secretKeyRef"] for v in self.container["env"]}
        self.assertEqual(
            env,
            {
                "GARAGE_RPC_SECRET": {"name": "garage-rpc-secret", "key": "rpcSecret"},
                "GARAGE_ADMIN_TOKEN": {
                    "name": "garage-admin-token",
                    "key": "adminToken",
                },
            },
        )

    def test_s3_and_headless_services_route_only_s3(self) -> None:
        headless = self.server["serviceName"]
        labels = self.server["template"]["metadata"]["labels"]
        for name in ("garage", headless):
            service = self.resources["Service", name]["spec"]
            self.assertEqual(service["selector"], labels)
            self.assertEqual(service.get("type", "ClusterIP"), "ClusterIP")
            self.assertNotIn("externalIPs", service)
            self.assertEqual(
                service["ports"], [{"name": "s3", "port": 3900, "targetPort": "s3"}]
            )
        self.assertNotIn("clusterIP", self.resources["Service", "garage"]["spec"])
        self.assertEqual(
            self.resources["Service", headless]["spec"]["clusterIP"], "None"
        )

    def test_https_ingress_uses_the_synced_certificate_and_s3_service(self) -> None:
        ingress = self.resources["Ingress", "garage"]
        self.assertEqual(ingress["apiVersion"], "networking.k8s.io/v1")
        self.assertEqual(
            ingress["metadata"]["annotations"],
            {
                "traefik.ingress.kubernetes.io/router.entrypoints": "websecure",
                "traefik.ingress.kubernetes.io/router.tls": "true",
            },
        )
        spec = ingress["spec"]
        self.assertEqual(spec["ingressClassName"], "traefik")
        self.assertNotIn("defaultBackend", spec)
        host = "s3.k8s-aux.simlun.se"
        tls = self.resources["ExternalSecret", "garage-tls"]["spec"]["target"]
        self.assertEqual(spec["tls"], [{"hosts": [host], "secretName": tls["name"]}])
        (rule,) = spec["rules"]
        self.assertEqual(rule["host"], host)
        (path,) = rule["http"]["paths"]
        self.assertEqual(path["path"], "/")
        self.assertEqual(path["pathType"], "Prefix")
        self.assertEqual(
            path["backend"], {"service": {"name": "garage", "port": {"number": 3900}}}
        )

    def test_admin_ingress_only_forwards_ui_and_v2_to_internal_admin_port(self) -> None:
        service = self.resources["Service", "garage-admin"]["spec"]
        self.assertEqual(
            service,
            {
                "type": "ClusterIP",
                "selector": self.server["template"]["metadata"]["labels"],
                "ports": [{"name": "admin", "port": 3903, "targetPort": "admin"}],
            },
        )
        ingress = self.resources["Ingress", "garage-admin"]
        self.assertEqual(
            ingress["metadata"]["annotations"],
            self.resources["Ingress", "garage"]["metadata"]["annotations"],
        )
        spec = ingress["spec"]
        self.assertNotIn("defaultBackend", spec)
        self.assertEqual(spec["ingressClassName"], "traefik")
        host = "garage.k8s-aux.simlun.se"
        self.assertEqual(spec["tls"], [{"hosts": [host], "secretName": "garage-tls"}])
        (rule,) = spec["rules"]
        self.assertEqual(rule["host"], host)
        self.assertCountEqual(
            rule["http"]["paths"],
            [
                {
                    "path": path,
                    "pathType": kind,
                    "backend": {
                        "service": {"name": "garage-admin", "port": {"number": 3903}}
                    },
                }
                for path, kind in (
                    ("/", "Exact"),
                    ("/favicon.ico", "Exact"),
                    ("/favicon.svg", "Exact"),
                    ("/ui/", "Prefix"),
                    ("/v2/", "Prefix"),
                )
            ],
        )
