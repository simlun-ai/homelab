"""Exercise the Backup smoke suite with disposable Talos, Kubernetes and S3 responses."""

import json
import ssl
import subprocess
import sys
import unittest
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "clusters/backup/smoke-tests"),
    str(ROOT / "clusters/common"),
]
import backup_kubernetes_checks  # noqa: E402
import run_backup_smoke_tests  # noqa: E402
import upgrade  # noqa: E402
from backup_session import BackupSession  # noqa: E402

import backup_talos_install as install  # noqa: E402
from homelab import smoke  # noqa: E402
from test_trust_talos_credentials import admin_kubeconfig  # noqa: E402
from test_trust_zfs_smoke_test import pool_status  # noqa: E402


def responses() -> dict[tuple[str, ...], bytes]:
    version, image = install.install_release.read(install.SCOPE)
    schematic = install.install_release.installer_schematic(image)
    return {
        ("version",): f"Client:\n  Tag: v0.0.0\nServer:\n  Tag: {version}\n".encode(),
        (
            "get",
            "systeminformation",
            "-o",
            "yaml",
        ): f"spec: {{uuid: {install.NODE_UUID}}}".encode(),
        (
            "get",
            upgrade.SCHEMATIC_TYPE,
            "image-factory-schematic",
            "-o",
            "yaml",
        ): f"spec: {{schematicId: {schematic}}}".encode(),
        ("get", "extensions", "-o", "yaml"): b"spec: {metadata: {name: zfs}}",
        ("read", "/sys/module/zfs/initstate"): b"live\n",
        (
            "get",
            "SystemDisks.block.talos.dev",
            "system-disk",
            "-o",
            "yaml",
        ): b"spec: {diskID: md127}",
        ("read", "/sys/class/block/md127/md/level"): b"raid1\n",
        ("read", "/sys/class/block/md127/md/raid_disks"): b"2\n",
        ("read", "/sys/class/block/md127/md/degraded"): b"0\n",
        ("read", "/sys/class/block/md127/md/sync_action"): b"idle\n",
        (
            "get",
            "volumestatus",
            "STATE",
            "-o",
            "yaml",
        ): b"spec: {phase: ready, encryptionProvider: luks2}",
        (
            "get",
            "volumestatus",
            "EPHEMERAL",
            "-o",
            "yaml",
        ): b"spec: {phase: ready, encryptionProvider: luks2}",
    }


def pool_report(key: str = "available") -> bytes:
    first, second = install.DATA_DISK_LINKS
    status = pool_status(
        pool_name="backup-data",
        members=(Path(first).name + "-part1", Path(second).name + "-part1"),
    )
    properties = (
        "encryption\taes-256-gcm\nencryptionroot\tbackup-data\nkeyformat\traw\n"
        "keylocation\tfile:///var/lib/backup-zfs/keys/data.key\n"
        f"keystatus\t{key}\nmountpoint\tnone\n"
    )
    report = json.dumps({"status": status.decode(), "properties": properties})
    return (
        f"10.10.0.15: pulled maintenance image\nBACKUP_ZFS_STATUS {report}\n".encode()
    )


METRICS_ISSUER = ("-n", "kube-system", "issuer.cert-manager.io/metrics-server-issuer")
METRICS_CERT = ("-n", "kube-system", "certificate.cert-manager.io/metrics-server")
METRICS_API = ("apiservice/v1beta1.metrics.k8s.io",)
VIEWER_METRICS = (
    "nodes.metrics.k8s.io",
    "--as=system:serviceaccount:headlamp:headlamp-viewer",
    "--as-group=system:authenticated",
    "--as-group=system:serviceaccounts",
    "--as-group=system:serviceaccounts:headlamp",
)


def metrics_responses() -> dict[tuple[str, ...], object]:
    ready = {"conditions": [{"type": "Ready", "status": "True"}]}
    return {
        METRICS_ISSUER: {"spec": {"selfSigned": {}}, "status": ready},
        METRICS_CERT: {
            "spec": {
                "secretName": "metrics-server",
                "issuerRef": {
                    "kind": "Issuer",
                    "name": "metrics-server-issuer",
                    "group": "cert-manager.io",
                },
            },
            "status": ready,
        },
        METRICS_API: {
            "metadata": {
                "annotations": {
                    "cert-manager.io/inject-ca-from": "kube-system/metrics-server"
                }
            },
            "spec": {
                "caBundle": "Y2E=",
                "service": {
                    "namespace": "kube-system",
                    "name": "metrics-server",
                    "port": 443,
                },
            },
            "status": {"conditions": [{"type": "Available", "status": "True"}]},
        },
        VIEWER_METRICS: {
            "items": [
                {
                    "metadata": {"name": "backup-cp1"},
                    "usage": {"cpu": "115m", "memory": "820Mi"},
                }
            ]
        },
    }


def run_with(
    replies: dict[tuple[str, ...], bytes],
    key: str = "available",
    reclaim: str = "Retain",
    expansion: bool | None = True,
    auto_assign: bool = False,
    traefik_ip: str = "10.10.0.210",
    default_class: str = "false",
    cert_manager_unavailable: str | None = None,
    cert_crd_pending: str | None = None,
    acme_resource: str | None = None,
    metrics_overrides: dict[tuple[str, ...], object] | None = None,
    eso_webhook: int = 1,
    store_established: str = "True",
    store_ready: str = "True",
    headlamp_store_ready: str = "True",
    tls_source: str = "backup/garage/tls",
    tls_ready: str = "True",
    rpc_source: str = "backup/garage/rpc-secret",
    admin_ready: str = "True",
    server_store: str = "garage-server",
    refresh_time: str = "2026-12-15T00:00:00Z",
    token_target: str = "garage-tls-reader",
    token_requester: str = "external-secrets",
    garage_ready: int = 1,
    garage_image: str = (
        "docker.io/dxflrs/garage:v2.6.0@sha256:"
        "4b5a318fc9fe2fbec5d3af590eeafe05d83492e6411266fa0b9e215c20264013"
    ),
    garage_phase: str = "Bound",
    data_capacity: str = "5Ti",
    service_ports: tuple[str, ...] = ("s3",),
    ingress_host: str = "s3.k8s-aux.simlun.se",
    ingress_secret: str = "garage-tls",
    ingress_port: int = 3900,
    admin_service: str = "ClusterIP",
    admin_root_type: str = "Exact",
    admin_status: dict[str, int] | None = None,
    admin_page: bytes = b"<title>Garage Web Admin</title>",
    https_status: int = 403,
    https_body: bytes = b"<Error><Code>AccessDenied</Code><Region>garage</Region></Error>",
    https_error: OSError | None = None,
    headlamp_available: int = 1,
    headlamp_service: str = "ClusterIP",
    headlamp_tls_source: str = "backup/headlamp/tls",
    headlamp_ingress_port: int = 80,
    headlamp_content: str = "text/html",
    headlamp_error: OSError | None = None,
    viewer_override: tuple[str, int, bytes] | None = None,
    suite: str = "all",
) -> tuple[smoke.SmokeResult, str]:
    output = StringIO()

    def read(*args: str) -> bytes:
        return replies[args]

    def crd(established: str) -> dict[str, object]:
        condition = {"type": "Established", "status": established}
        return {"status": {"conditions": [condition]}}

    available = {"status": {"availableReplicas": 1}}
    ready = {"status": {"numberReady": 1}}
    eso = ("-n", "external-secrets")
    metallb = ("-n", "metallb-system")
    zfs = ("-n", "openebs-zfs")
    kube_responses: dict[tuple[str, ...], object] = {
        (*eso, "deployment/external-secrets"): available,
        (*eso, "deployment/external-secrets-cert-controller"): available,
        (*eso, "deployment/external-secrets-webhook"): {
            "status": {"availableReplicas": eso_webhook}
        },
        ("crd/externalsecrets.external-secrets.io",): crd("True"),
        ("crd/secretstores.external-secrets.io",): crd(store_established),
        (*metallb, "deployment/metallb-controller"): available,
        (*metallb, "daemonset/metallb-speaker"): ready,
        (*metallb, "ipaddresspool/backup-services"): {
            "spec": {
                "addresses": ["10.10.0.210-10.10.0.219"],
                "autoAssign": auto_assign,
            }
        },
        (*metallb, "l2advertisement/backup-services"): {
            "spec": {"ipAddressPools": ["backup-services"]}
        },
        ("-n", "traefik", "deployment/traefik"): available,
        ("-n", "traefik", "service/traefik"): {
            "spec": {
                "type": "LoadBalancer",
                "allocateLoadBalancerNodePorts": False,
                "ports": [{"port": 443, "protocol": "TCP"}],
            },
            "status": {"loadBalancer": {"ingress": [{"ip": traefik_ip}]}},
        },
        ("ingressclass/traefik",): {
            "spec": {"controller": "traefik.io/ingress-controller"},
            "metadata": {
                "annotations": {
                    "ingressclass.kubernetes.io/is-default-class": default_class
                }
            },
        },
        ("storageclass", "backup-zfs-retain"): {
            "provisioner": "zfs.csi.openebs.io",
            "reclaimPolicy": reclaim,
            **({"allowVolumeExpansion": expansion} if expansion is not None else {}),
            "volumeBindingMode": "WaitForFirstConsumer",
            "parameters": {
                "fstype": "zfs",
                "poolname": "backup-data",
                "compression": "lz4",
            },
        },
        ("csinode", "backup-cp1"): {
            "spec": {"drivers": [{"name": "zfs.csi.openebs.io"}]}
        },
        (*zfs, "daemonset/zfs-localpv-node"): ready,
        (*zfs, "deployment/zfs-localpv-controller"): available,
    }

    for deployment in (
        "cert-manager",
        "cert-manager-cainjector",
        "cert-manager-webhook",
    ):
        kube_responses["-n", "cert-manager", f"deployment/{deployment}"] = {
            "status": {
                "availableReplicas": 0 if deployment == cert_manager_unavailable else 1
            }
        }
    for kind in ("issuers", "clusterissuers", "certificates", "certificaterequests"):
        kube_responses[f"crd/{kind}.cert-manager.io",] = crd(
            "False" if kind == cert_crd_pending else "True"
        )
    for kind in ("issuers", "clusterissuers"):
        issuers: list[object] = (
            [{"spec": {"selfSigned": {}}}] if kind == "issuers" else []
        )
        if kind == acme_resource:
            issuers.append({"spec": {"acme": {"email": "private"}}})
        kube_responses[f"{kind}.cert-manager.io", "--all-namespaces"] = {
            "items": issuers
        }

    kube_responses.update(metrics_responses())
    kube_responses.update(metrics_overrides or {})

    garage = ("-n", "garage")
    kube_responses[*garage, "statefulset/garage"] = {
        "spec": {"replicas": 1},
        "status": {
            "readyReplicas": garage_ready,
            "currentRevision": "garage-1",
            "updateRevision": "garage-1",
        },
    }
    kube_responses[*garage, "pod/garage-0"] = {
        "spec": {"containers": [{"name": "garage", "image": garage_image}]}
    }
    for name, size in (("garage-meta", "64Gi"), ("garage-data", "5Ti")):
        kube_responses[*garage, f"pvc/{name}"] = {
            "spec": {
                "accessModes": ["ReadWriteOnce"],
                "storageClassName": "backup-zfs-retain",
                "resources": {"requests": {"storage": size}},
            },
            "status": {
                "phase": garage_phase,
                "capacity": {
                    "storage": data_capacity if name == "garage-data" else size
                },
            },
        }
    kube_responses[*garage, "service/garage"] = {
        "spec": {
            "type": "ClusterIP",
            "selector": {"app.kubernetes.io/name": "garage"},
            "ports": [
                {"port": 3900, "targetPort": target, "protocol": "TCP"}
                for target in service_ports
            ],
        }
    }
    kube_responses[*garage, "service/garage-admin"] = {
        "spec": {
            "type": admin_service,
            "selector": {"app.kubernetes.io/name": "garage"},
            "ports": [{"port": 3903, "targetPort": "admin", "protocol": "TCP"}],
        }
    }
    headlamp = ("-n", "headlamp")
    kube_responses[*headlamp, "deployment/headlamp"] = {
        "metadata": {"generation": 2},
        "spec": {
            "replicas": 1,
            "template": {"spec": {"serviceAccountName": "headlamp"}},
        },
        "status": {
            "observedGeneration": 2,
            "replicas": 1,
            "updatedReplicas": 1,
            "availableReplicas": headlamp_available,
        },
    }
    kube_responses[*headlamp, "service/headlamp"] = {
        "spec": {
            "type": headlamp_service,
            "ports": [{"port": 80, "targetPort": "http", "protocol": "TCP"}],
        }
    }
    kube_responses[*headlamp, "serviceaccount/headlamp-viewer"] = {
        "automountServiceAccountToken": False
    }
    for namespace, source, synced in (
        ("garage", tls_source, tls_ready),
        ("headlamp", headlamp_tls_source, "True"),
    ):
        name = f"{namespace}-tls"
        kube_responses[
            "-n", namespace, f"externalsecret.external-secrets.io/{name}"
        ] = {
            "spec": {
                "dataFrom": [{"extract": {"key": source}}],
                "secretStoreRef": {"kind": "SecretStore", "name": name},
                "target": {
                    "name": name,
                    "template": {"type": "kubernetes.io/tls"},
                },
            },
            "status": {
                "conditions": [{"type": "Ready", "status": synced}],
                "refreshTime": refresh_time,
            },
        }
    for namespace, name, host, secret, port in (
        ("garage", "garage", ingress_host, ingress_secret, ingress_port),
        ("garage", "garage-admin", "garage.k8s-aux.simlun.se", "garage-tls", 3903),
        (
            "headlamp",
            "headlamp",
            "headlamp-backup.k8s-aux.simlun.se",
            "headlamp-tls",
            headlamp_ingress_port,
        ),
    ):
        routes = {"/": "Prefix"}
        if name == "garage-admin":
            routes = {
                "/": admin_root_type,
                "/ui/": "Prefix",
                "/v2/": "Prefix",
                "/favicon.ico": "Exact",
                "/favicon.svg": "Exact",
            }
        paths = [
            {
                "path": path,
                "pathType": kind,
                "backend": {"service": {"name": name, "port": {"number": port}}},
            }
            for path, kind in routes.items()
        ]
        kube_responses["-n", namespace, f"ingress/{name}"] = {
            "metadata": {
                "annotations": {
                    "traefik.ingress.kubernetes.io/router.entrypoints": "websecure",
                    "traefik.ingress.kubernetes.io/router.tls": "true",
                },
            },
            "spec": {
                "ingressClassName": "traefik",
                "tls": [{"hosts": [host], "secretName": secret}],
                "rules": [{"host": host, "http": {"paths": paths}}],
            },
        }
    for namespace, store, status in (
        ("garage", "garage-tls", store_ready),
        ("garage", "garage-server", store_ready),
        ("headlamp", "headlamp-tls", headlamp_store_ready),
    ):
        scope = ("-n", namespace)
        account = f"{store}-reader"
        kube_responses[*scope, f"secretstore.external-secrets.io/{store}"] = {
            "status": {"conditions": [{"type": "Ready", "status": status}]}
        }
        kube_responses[*scope, f"serviceaccount/{account}"] = {
            "automountServiceAccountToken": False
        }
        kube_responses[*scope, f"role/{account}"] = {
            "rules": [
                {
                    "apiGroups": [""],
                    "resources": ["serviceaccounts/token"],
                    "resourceNames": [
                        token_target if store == "garage-tls" else account
                    ],
                    "verbs": ["create"],
                }
            ]
        }
        kube_responses[*scope, f"rolebinding/{account}"] = {
            "roleRef": {
                "apiGroup": "rbac.authorization.k8s.io",
                "kind": "Role",
                "name": account,
            },
            "subjects": [
                {
                    "kind": "ServiceAccount",
                    "namespace": "external-secrets",
                    "name": token_requester,
                }
            ],
        }
    for name, field, path, synced in (
        ("garage-rpc-secret", "rpcSecret", rpc_source, "True"),
        ("garage-admin-token", "adminToken", "backup/garage/admin-token", admin_ready),
    ):
        kube_responses[*garage, f"externalsecret.external-secrets.io/{name}"] = {
            "spec": {
                "secretStoreRef": {"kind": "SecretStore", "name": server_store},
                "target": {"name": name},
                "data": [
                    {
                        "secretKey": field,
                        "remoteRef": {"key": path, "property": "value"},
                    }
                ],
            },
            "status": {
                "conditions": [{"type": "Ready", "status": synced}],
                "refreshTime": refresh_time,
            },
        }

    def can_i(
        command: list[str], **_kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        assert command[3:5] == ["auth", "can-i"]
        assert set(command[8:]) == {
            "--as=system:serviceaccount:headlamp:headlamp-viewer",
            "--as-group=system:authenticated",
            "--as-group=system:serviceaccounts",
            "--as-group=system:serviceaccounts:headlamp",
        }
        check = " ".join(command[5:8])
        allowed = {
            "list nodes --all-namespaces": True,
            "list pods --all-namespaces": True,
            "get secrets --namespace=headlamp": False,
            "list secrets --namespace=garage": False,
            "patch deployments.apps --namespace=headlamp": False,
        }[check]
        if viewer_override and viewer_override[0] == check:
            return subprocess.CompletedProcess(command, *viewer_override[1:])
        return (
            subprocess.CompletedProcess(command, 0, b"yes\n")
            if allowed
            else subprocess.CompletedProcess(command, 1, b"no\n")
        )

    def kubectl(command: list[str], **_kwargs: object) -> bytes:
        args = tuple(command[command.index("get") + 1 : -2])
        return json.dumps(kube_responses[args]).encode()

    with (
        ExitStack() as stack,
        patch.object(BackupSession, "read", side_effect=read),
        patch.object(
            install.maintenance, "debug_python", return_value=pool_report(key)
        ),
        patch.object(install.bootstrap, "executable", return_value="/kubectl"),
        patch.object(
            install.bootstrap,
            "capture_bundle",
            return_value=read("get", "systeminformation", "-o", "yaml"),
        ),
        patch.object(
            install.config, "kubernetes_client", return_value=admin_kubeconfig()
        ) as fetch,
        patch.object(
            backup_kubernetes_checks.subprocess,
            "check_output",
            side_effect=kubectl,
        ),
        patch.object(
            backup_kubernetes_checks.subprocess, "run", side_effect=can_i
        ) as auth,
        patch("http.client.HTTPSConnection") as https,
        redirect_stdout(output),
    ):
        connection = MagicMock()
        ui = MagicMock()

        admin = MagicMock()
        statuses = {
            "/": 302,
            "/ui/": 200,
            "/v2/GetClusterStatus": 403,
            "/metrics": 404,
            "/health": 404,
            "/v0/status": 404,
            "/v1/status": 404,
        }
        statuses.update(admin_status or {})

        def request_admin(method: str, path: str) -> None:
            assert method == "GET"
            reply = admin.getresponse.return_value.__enter__.return_value
            reply.status = statuses[path]
            reply.getheader.return_value = "/ui/"
            reply.read.return_value = admin_page

        admin.request.side_effect = request_admin

        def connect(host: str, timeout: int) -> MagicMock:
            assert timeout == 10
            return {
                "s3.k8s-aux.simlun.se": connection,
                "garage.k8s-aux.simlun.se": admin,
                "headlamp-backup.k8s-aux.simlun.se": ui,
            }[host]

        https.side_effect = connect
        ui.request.side_effect = headlamp_error
        page = ui.getresponse.return_value.__enter__.return_value
        page.status = 200
        page.headers.get_content_type.return_value = headlamp_content
        connection.request.side_effect = https_error
        response = connection.getresponse.return_value.__enter__.return_value
        response.status = https_status
        response.read.return_value = https_body
        result = run_backup_smoke_tests.run_checks(BackupSession([], -1, stack), suite)
        fetch.assert_called_once()
        if suite == "infrastructure":
            auth.assert_not_called()
            https.assert_not_called()
            return result, output.getvalue()
        if viewer_override is None:
            assert auth.call_count == 5
        https.assert_has_calls(
            [
                call("s3.k8s-aux.simlun.se", timeout=10),
                call("headlamp-backup.k8s-aux.simlun.se", timeout=10),
            ],
            any_order=True,
        )
        if not admin_status and admin_page.startswith(b"<title>"):
            admin.request.assert_has_calls(
                [call("GET", path) for path in statuses], any_order=True
            )
            assert admin.close.call_count == len(statuses)
        ui.request.assert_called_once_with("GET", "/")
        ui.close.assert_called_once()
        connection.request.assert_called_once_with("GET", "/")
        connection.close.assert_called_once()
    return result, output.getvalue()


class BackupSmokeTests(unittest.TestCase):
    def test_running_installation_passes_all_checks(self) -> None:
        result, output = run_with(responses())
        self.assertTrue(result.wasSuccessful(), output)
        self.assertEqual(result.testsRun, 36)
        self.assertEqual(output.count("PASS"), 36)

    def test_suites_are_independent_and_cover_each_check_once(self) -> None:
        infra, first = run_with(
            responses(), suite="infrastructure", garage_ready=0, headlamp_available=0
        )
        workload, second = run_with(responses(), suite="workload", eso_webhook=0)
        _, combined = run_with(responses())
        for result, output in ((infra, first), (workload, second)):
            self.assertTrue(result.wasSuccessful(), output)
        self.assertEqual(infra.testsRun, 17)
        self.assertEqual(workload.testsRun, 19)
        self.assertIn("external secrets ready", first)
        self.assertIn("metrics server api available", first)
        self.assertIn("metrics server reports node usage to viewer", second)
        self.assertIn("openbao stores ready", second)
        self.assertEqual(combined, first + second)
        self.assertEqual(len(set(combined.splitlines())), 36)

    def test_combined_run_reports_both_failures_and_one_summary(self) -> None:
        result, output = run_with(responses(), eso_webhook=0, garage_ready=0)
        self.assertIn("FAIL  BackupKubernetes / external secrets ready", output)
        self.assertIn("FAIL  BackupKubernetes / garage server ready", output)
        with redirect_stdout(StringIO()) as summary:
            self.assertEqual(smoke.exit_status(result), 1)
        self.assertEqual(summary.getvalue(), "34/36 checks passed\n")

    def test_cert_manager_requires_all_deployments_and_internal_apis(self) -> None:
        for deployment in (
            "cert-manager",
            "cert-manager-cainjector",
            "cert-manager-webhook",
        ):
            result, output = run_with(responses(), cert_manager_unavailable=deployment)
            self.assertEqual(len(result.failures), 1, output)
            self.assertIn(
                f"deployment/{deployment} must have one ready instance", output
            )
        for kind in (
            "issuers",
            "clusterissuers",
            "certificates",
            "certificaterequests",
        ):
            result, output = run_with(responses(), cert_crd_pending=kind)
            self.assertEqual(len(result.failures), 1, output)
            self.assertIn(f"crd/{kind}.cert-manager.io is not Established", output)

    def test_backup_rejects_acme_issuers_at_both_scopes(self) -> None:
        for kind in ("issuers", "clusterissuers"):
            result, output = run_with(responses(), acme_resource=kind)
            self.assertEqual(len(result.failures), 1, output)
            self.assertIn(f"Unexpected ACME issuer in {kind}.cert-manager.io", output)
            self.assertNotIn("private", output)

    def test_metrics_requires_ready_local_issuer_and_certificate(self) -> None:
        for resource in (METRICS_ISSUER, METRICS_CERT):
            pending = {"status": {"conditions": [{"type": "Ready", "status": "False"}]}}
            result, output = run_with(
                responses(), metrics_overrides={resource: pending}
            )
            self.assertEqual(len(result.failures), 1, output)
            self.assertIn(f"{resource[-1]} is not Ready", output)

    def test_metrics_requires_available_api_and_ca_verification(self) -> None:
        for path, value in (
            (("status", "conditions"), [{"type": "Available", "status": "False"}]),
            (
                ("metadata", "annotations"),
                {"cert-manager.io/inject-ca-from": "other/ca"},
            ),
            (("spec", "caBundle"), ""),
            (("spec", "insecureSkipTLSVerify"), True),
            (("spec", "service"), {"name": "other", "namespace": "kube-system"}),
        ):
            with self.subTest(path=path):
                api = metrics_responses()[METRICS_API]
                assert isinstance(api, dict)
                api[path[0]][path[1]] = value
                result, output = run_with(
                    responses(), metrics_overrides={METRICS_API: api}
                )
                self.assertEqual(len(result.failures), 1, output)
                self.assertIn("FAIL  BackupKubernetes / metrics server api", output)

    def test_metrics_requires_cpu_and_memory_for_backup_node_as_viewer(self) -> None:
        for name, usage in (
            ("other", {"cpu": "1m", "memory": "1Mi"}),
            ("backup-cp1", {"cpu": "1m"}),
            ("backup-cp1", {"memory": "1Mi"}),
        ):
            node = {"metadata": {"name": name}, "usage": usage}
            result, output = run_with(
                responses(), metrics_overrides={VIEWER_METRICS: {"items": [node]}}
            )
            self.assertEqual(len(result.failures), 1, output)
            self.assertIn("FAIL  BackupKubernetes / metrics server reports", output)

    def test_garage_ingress_requires_expected_host_tls_and_s3_port(self) -> None:
        for result, output in (
            run_with(responses(), ingress_host="wrong.example"),
            run_with(responses(), ingress_secret="wrong-secret"),
            run_with(responses(), ingress_port=3903),
        ):
            self.assertEqual(len(result.failures), 1)
            self.assertIn("FAIL  BackupKubernetes / garage ingress", output)

    def test_garage_admin_rejects_broad_routes_and_unprotected_endpoints(self) -> None:
        for result, output in (
            run_with(responses(), admin_service="LoadBalancer"),
            run_with(responses(), admin_root_type="Prefix"),
            run_with(responses(), admin_page=b"private error"),
            *(
                run_with(responses(), admin_status={path: 200})
                for path in (
                    "/v2/GetClusterStatus",
                    "/health",
                    "/metrics",
                    "/v1/status",
                    "/v0/status",
                )
            ),
        ):
            self.assertEqual(len(result.failures), 1, output)
            self.assertIn("FAIL  BackupKubernetes / garage admin", output)
            self.assertNotIn("private error", output)

    def test_garage_requires_trusted_https_and_s3_denial(self) -> None:
        for result, output in (
            run_with(responses(), https_error=ssl.SSLCertVerificationError("private")),
            run_with(responses(), https_status=200),
            run_with(responses(), https_status=301),
            run_with(responses(), https_body=b"private proxy error"),
            run_with(responses(), https_body=b"<Error><Code>private</Code></Error>"),
        ):
            self.assertEqual(len(result.failures), 1)
            self.assertIn("FAIL  BackupKubernetes / garage https", output)
            self.assertNotIn("private", output)

    def test_garage_requires_ready_server_and_bound_storage(self) -> None:
        for (result, output), message in (
            (run_with(responses(), garage_ready=0), "one ready replica"),
            (
                run_with(responses(), garage_image="docker.io/dxflrs/garage:v2.4.1"),
                "Garage pod image differs",
            ),
            (
                run_with(
                    responses(),
                    garage_image="docker.io/dxflrs/garage:v2.6.0@sha256:" + "0" * 64,
                ),
                "Garage pod image differs",
            ),
            (run_with(responses(), garage_phase="Pending"), "garage-meta"),
            (run_with(responses(), data_capacity="4Ti"), "garage-data capacity"),
        ):
            self.assertEqual(len(result.failures), 1)
            self.assertIn(message, output)

    def test_garage_service_must_only_route_s3(self) -> None:
        for ports in (("s3", "admin"), ("rpc",)):
            with self.subTest(ports=ports):
                result, output = run_with(responses(), service_ports=ports)
                self.assertEqual(len(result.failures), 1)
                self.assertIn("FAIL  BackupKubernetes / garage service", output)

    def test_headlamp_requires_ready_internal_service_and_own_tls(self) -> None:
        for (result, output), check in (
            (run_with(responses(), headlamp_available=0), "deployment"),
            (run_with(responses(), headlamp_service="LoadBalancer"), "service"),
            (run_with(responses(), headlamp_tls_source="backup/garage/tls"), "tls"),
            (run_with(responses(), headlamp_ingress_port=3900), "ingress"),
            (run_with(responses(), headlamp_content="application/xml"), "https"),
            (run_with(responses(), headlamp_error=ssl.SSLError("private")), "https"),
        ):
            self.assertEqual(len(result.failures), 1, output)
            self.assertIn(f"FAIL  BackupKubernetes / headlamp {check}", output)
            self.assertNotIn("private", output)

    def test_headlamp_rejects_missing_or_excessive_access_and_api_errors(self) -> None:
        for override in (
            ("list nodes --all-namespaces", 1, b"no"),
            ("get secrets --namespace=headlamp", 0, b"yes"),
            ("patch deployments.apps --namespace=headlamp", 0, b"yes"),
            ("list secrets --namespace=garage", 1, b"private"),
        ):
            result, output = run_with(responses(), viewer_override=override)
            self.assertEqual(len(result.failures), 1, output)
            self.assertIn("FAIL  BackupKubernetes / headlamp viewer", output)
            self.assertNotIn("private", output)

    def test_headlamp_needs_its_own_ready_store(self) -> None:
        result, output = run_with(responses(), headlamp_store_ready="False")
        self.assertEqual(len(result.failures), 1)
        self.assertIn(
            "headlamp/secretstore.external-secrets.io/headlamp-tls is not Ready", output
        )

    def test_garage_requires_ready_store_and_successful_refresh(self) -> None:
        for (result, output), message in (
            (run_with(responses(), tls_source="wrong/path"), "wrong/path"),
            (
                run_with(responses(), store_ready="False"),
                "garage/secretstore.external-secrets.io/garage-tls is not Ready",
            ),
            (
                run_with(responses(), tls_ready="False"),
                "garage/externalsecret.external-secrets.io/garage-tls is not Ready",
            ),
            (run_with(responses(), refresh_time=""), "garage-tls has never refreshed"),
            (
                run_with(responses(), rpc_source="backup/garage/admin-token"),
                "backup/garage/rpc-secret",
            ),
            (run_with(responses(), server_store="garage-tls"), "garage-server"),
            (
                run_with(responses(), admin_ready="False"),
                "garage-admin-token is not Ready",
            ),
        ):
            self.assertFalse(result.wasSuccessful())
            self.assertIn(message, output)

    def test_external_secrets_requires_webhook(self) -> None:
        result, output = run_with(responses(), eso_webhook=0)
        self.assertFalse(result.wasSuccessful())
        self.assertIn("deployment/external-secrets-webhook", output)

    def test_external_secrets_requires_established_store_api(self) -> None:
        result, output = run_with(responses(), store_established="False")
        self.assertFalse(result.wasSuccessful())
        self.assertIn("secretstores.external-secrets.io is not Established", output)

    def test_reader_requires_exact_token_target_and_requester(self) -> None:
        for result, output in (
            run_with(responses(), token_target="default"),
            run_with(responses(), token_requester="default"),
        ):
            self.assertFalse(result.wasSuccessful())
            self.assertIn(
                "FAIL  BackupKubernetes / openbao reader token grants", output
            )

    def test_metallb_rejects_automatic_allocation(self) -> None:
        result, output = run_with(responses(), auto_assign=True)
        self.assertFalse(result.wasSuccessful())
        self.assertIn("Automatic allocation must be disabled", output)

    def test_traefik_requires_reserved_address(self) -> None:
        result, output = run_with(responses(), traefik_ip="10.10.0.211")
        self.assertFalse(result.wasSuccessful())
        self.assertIn("10.10.0.210", output)

    def test_traefik_requires_explicit_class_selection(self) -> None:
        result, output = run_with(responses(), default_class="true")
        self.assertFalse(result.wasSuccessful())
        self.assertIn("FAIL  BackupKubernetes / traefik", output)

    def test_running_pool_must_have_its_key_available(self) -> None:
        result, output = run_with(responses(), key="unavailable")
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(len(result.failures), 1)
        self.assertIn("backup-data must report keystatus=available", output)

    def test_running_localpv_class_must_retain_datasets(self) -> None:
        result, output = run_with(responses(), reclaim="Delete")
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(len(result.failures), 1)
        self.assertIn("Unexpected reclaimPolicy on backup-zfs-retain", output)

    def test_running_localpv_class_must_allow_expansion(self) -> None:
        for expansion in (False, None):
            with self.subTest(expansion=expansion):
                result, output = run_with(responses(), expansion=expansion)
                self.assertEqual(len(result.failures), 1)
                self.assertIn("backup-zfs-retain must allow volume expansion", output)

    def test_degraded_mirror_and_unencrypted_volume_report_separate_failures(
        self,
    ) -> None:
        replies = responses()
        replies["read", "/sys/class/block/md127/md/degraded"] = b"1\n"
        replies["get", "volumestatus", "STATE", "-o", "yaml"] = (
            b"spec: {phase: ready, encryptionProvider: none}"
        )
        result, output = run_with(replies)
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(len(result.failures), 2)
        self.assertIn("degraded must be 0", output)
        self.assertIn("STATE must use LUKS2", output)
        self.assertIn("PASS  BackupStorage / ephemeral volume ready with luks2", output)

    def test_running_upgrade_schematic_requires_its_extensions(self) -> None:
        (node,) = upgrade.profile(install.SCOPE)
        identifier = upgrade.schematic.read_id(node.schematic)
        image = f"factory.talos.dev/metal-installer/{identifier}@sha256:{'2' * 64}"
        with patch.object(
            install.install_release, "read", return_value=("v1.14.5", image)
        ):
            replies = responses()
            replies["get", "extensions", "-o", "yaml"] = (
                b"spec: {metadata: {name: schematic}}"
            )
            result, output = run_with(replies)
        self.assertFalse(result.wasSuccessful())
        self.assertIn("Missing Talos extensions: zfs", output)
