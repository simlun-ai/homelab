"""Verify infrastructure and workloads running on Backup Kubernetes."""

import http.client
import json
import subprocess
import xml.etree.ElementTree as ET
from typing import cast

import yaml
from backup_session import BackupSession

import backup_talos_install as install
from homelab.openbao_consumers import load_consumers
from homelab.smoke import SmokeCase
from homelab.talos import authority, bootstrap, credentials

DRIVER = "zfs.csi.openebs.io"
GARAGE_HOST = "s3.k8s-aux.simlun.se"
GARAGE_ADMIN_HOST = "garage.k8s-aux.simlun.se"
HEADLAMP_HOST = "headlamp-backup.k8s-aux.simlun.se"

VIEWER_ARGS = (
    "--as=system:serviceaccount:headlamp:headlamp-viewer",
    "--as-group=system:authenticated",
    "--as-group=system:serviceaccounts",
    "--as-group=system:serviceaccounts:headlamp",
)


class BackupKubernetes(SmokeCase[BackupSession]):
    report_group = "BackupKubernetes"

    def setUp(self) -> None:
        self.kubectl = bootstrap.executable(install.SCOPE / "bin/kubectl", "kubectl")
        self.fd = self.session.kube_fd

    def read(self, *args: str) -> object:
        return json.loads(
            subprocess.check_output(
                [
                    self.kubectl,
                    "--kubeconfig",
                    f"/proc/self/fd/{self.fd}",
                    "get",
                    *args,
                    "-o",
                    "json",
                ],
                pass_fds=(self.fd,),
                timeout=15,
            )
        )

    def check_ready(self, namespace: str, workload: str, field: str) -> None:
        status = authority.field(self.read("-n", namespace, workload), "status")
        self.assertEqual(
            authority.field(status, field),
            1,
            f"{workload} must have one ready instance",
        )

    def check_condition(self, item: object, name: str, expected: str) -> None:
        conditions = authority.field(authority.field(item, "status"), "conditions")
        self.assertTrue(
            isinstance(conditions, list)
            and any(
                authority.field(condition, "type") == expected
                and authority.field(condition, "status") == "True"
                for condition in cast(list[object], conditions)
            ),
            f"{name} is not {expected}",
        )

    def ready_resource(self, namespace: str, resource: str) -> object:
        item = self.read("-n", namespace, resource)
        self.check_condition(item, f"{namespace}/{resource}", "Ready")
        return item

    def single_entry(self, resource: object, field: str) -> object:
        entries = authority.field(resource, field)
        self.assertIsInstance(entries, list)
        items = cast(list[object], entries)
        self.assertEqual(len(items), 1, f"Expected one entry in {field}")
        return items[0]


class BackupInfrastructure(BackupKubernetes):
    def test_kubernetes_admin_certificate_expires_in_eight_hours(self) -> None:
        credentials.check_admin_kubeconfig_expiry(self.fd)

    def check_crds(self, group: str, *kinds: str) -> None:
        for kind in kinds:
            crd = f"crd/{kind}.{group}"
            self.check_condition(self.read(crd), crd, "Established")

    def test_cert_manager_ready(self) -> None:
        for deployment in (
            "cert-manager",
            "cert-manager-cainjector",
            "cert-manager-webhook",
        ):
            self.check_ready(
                "cert-manager", f"deployment/{deployment}", "availableReplicas"
            )
        self.check_crds(
            "cert-manager.io",
            "issuers",
            "clusterissuers",
            "certificates",
            "certificaterequests",
        )

    def test_cert_manager_has_no_acme_issuers(self) -> None:
        for resource in ("issuers.cert-manager.io", "clusterissuers.cert-manager.io"):
            issuers = self.read(resource, "--all-namespaces")
            items = authority.field(issuers, "items")
            self.assertIsInstance(items, list)
            for item in cast(list[object], items):
                spec = authority.field(item, "spec")
                self.assertIsInstance(spec, dict)
                self.assertTrue(
                    "acme" not in cast(dict[str, object], spec),
                    f"Unexpected ACME issuer in {resource} on Backup",
                )

    def test_external_secrets_ready(self) -> None:
        for deployment in (
            "external-secrets",
            "external-secrets-cert-controller",
            "external-secrets-webhook",
        ):
            self.check_ready(
                "external-secrets", f"deployment/{deployment}", "availableReplicas"
            )
        self.check_crds("external-secrets.io", "externalsecrets", "secretstores")

    def test_metrics_server_local_certificate_ready(self) -> None:
        issuer = self.ready_resource(
            "kube-system", "issuer.cert-manager.io/metrics-server-issuer"
        )
        self.assertIn(
            "selfSigned", cast(dict[str, object], authority.field(issuer, "spec"))
        )
        cert = self.ready_resource(
            "kube-system", "certificate.cert-manager.io/metrics-server"
        )
        spec = authority.field(cert, "spec")
        self.assertEqual(authority.field(spec, "secretName"), "metrics-server")
        self.assertEqual(
            authority.field(spec, "issuerRef"),
            {
                "name": "metrics-server-issuer",
                "kind": "Issuer",
                "group": "cert-manager.io",
            },
        )

    def test_metrics_server_api_available_with_verified_tls(self) -> None:
        name = "apiservice/v1beta1.metrics.k8s.io"
        api = self.read(name)
        self.check_condition(api, name, "Available")
        annotations = authority.field(authority.field(api, "metadata"), "annotations")
        self.assertEqual(
            authority.field(annotations, "cert-manager.io/inject-ca-from"),
            "kube-system/metrics-server",
        )
        spec = cast(dict[str, object], authority.field(api, "spec"))
        self.assertIs(spec.get("insecureSkipTLSVerify", False), False)
        self.assertTrue(spec.get("caBundle"), "Missing Metrics Server CA bundle")
        service = spec["service"]
        self.assertEqual(authority.field(service, "name"), "metrics-server")
        self.assertEqual(authority.field(service, "namespace"), "kube-system")

    def test_metallb_ready_with_reserved_pool(self) -> None:
        namespace = "metallb-system"
        self.check_ready(
            namespace, "deployment/metallb-controller", "availableReplicas"
        )
        self.check_ready(namespace, "daemonset/metallb-speaker", "numberReady")
        pool = self.read("-n", namespace, "ipaddresspool/backup-services")
        spec = authority.field(pool, "spec")
        self.assertEqual(
            authority.field(spec, "addresses"), ["10.10.0.210-10.10.0.219"]
        )
        self.assertIs(
            authority.field(spec, "autoAssign"),
            False,
            "Automatic allocation must be disabled",
        )
        advert = self.read("-n", namespace, "l2advertisement/backup-services")
        self.assertEqual(
            authority.field(authority.field(advert, "spec"), "ipAddressPools"),
            ["backup-services"],
        )

    def test_traefik_ready_on_reserved_https_address(self) -> None:
        self.check_ready("traefik", "deployment/traefik", "availableReplicas")
        service = self.read("-n", "traefik", "service/traefik")
        spec = authority.field(service, "spec")
        self.assertEqual(authority.field(spec, "type"), "LoadBalancer")
        self.assertIs(authority.field(spec, "allocateLoadBalancerNodePorts"), False)
        port = self.single_entry(spec, "ports")
        self.assertEqual(authority.field(port, "port"), 443)
        self.assertEqual(authority.field(port, "protocol"), "TCP")
        status = authority.field(service, "status")
        ingress = self.single_entry(authority.field(status, "loadBalancer"), "ingress")
        self.assertEqual(authority.field(ingress, "ip"), "10.10.0.210")

        ingress_class = self.read("ingressclass/traefik")
        self.assertEqual(
            authority.field(authority.field(ingress_class, "spec"), "controller"),
            "traefik.io/ingress-controller",
        )
        annotations = authority.field(
            authority.field(ingress_class, "metadata"), "annotations"
        )
        self.assertEqual(
            authority.field(annotations, "ingressclass.kubernetes.io/is-default-class"),
            "false",
        )

    def test_zfs_localpv_ready_with_retained_storage(self) -> None:
        storage = self.read("storageclass", "backup-zfs-retain")
        self.assertIsInstance(storage, dict)
        self.assertIs(
            cast(dict[str, object], storage).get("allowVolumeExpansion"),
            True,
            "backup-zfs-retain must allow volume expansion",
        )
        expected: dict[str, object] = {
            "provisioner": DRIVER,
            "reclaimPolicy": "Retain",
            "volumeBindingMode": "WaitForFirstConsumer",
            "parameters": {
                "fstype": "zfs",
                "poolname": "backup-data",
                "compression": "lz4",
            },
        }
        for field, value in expected.items():
            self.assertEqual(
                authority.field(storage, field),
                value,
                f"Unexpected {field} on backup-zfs-retain",
            )
        node = self.read("csinode", "backup-cp1")
        drivers = authority.field(authority.field(node, "spec"), "drivers")
        self.assertTrue(
            isinstance(drivers, list)
            and any(
                authority.field(driver, "name") == DRIVER
                for driver in cast(list[object], drivers)
            ),
            f"{DRIVER} must be registered on backup-cp1",
        )
        self.check_ready("openebs-zfs", "daemonset/zfs-localpv-node", "numberReady")
        self.check_ready(
            "openebs-zfs", "deployment/zfs-localpv-controller", "availableReplicas"
        )


class BackupWorkloads(BackupKubernetes):
    def test_metrics_server_reports_node_usage_to_viewer(self) -> None:
        metrics = self.read("nodes.metrics.k8s.io", *VIEWER_ARGS)
        node = self.single_entry(metrics, "items")
        self.assertEqual(
            authority.field(authority.field(node, "metadata"), "name"), "backup-cp1"
        )
        usage = cast(dict[str, object], authority.field(node, "usage"))
        for resource in ("cpu", "memory"):
            self.assertTrue(
                usage.get(resource), f"Missing {resource} usage for backup-cp1"
            )

    def test_openbao_stores_ready(self) -> None:
        for reader in load_consumers(install.SCOPE).values():
            self.ready_resource(
                reader.namespace, f"secretstore.external-secrets.io/{reader.name}"
            )

    def external_secret(self, namespace: str, name: str, store: str) -> object:
        item = self.ready_resource(
            namespace, f"externalsecret.external-secrets.io/{name}"
        )
        spec = authority.field(item, "spec")
        self.assertEqual(
            authority.field(spec, "secretStoreRef"),
            {"kind": "SecretStore", "name": store},
        )
        self.assertEqual(authority.field(authority.field(spec, "target"), "name"), name)
        self.assertTrue(
            authority.field(authority.field(item, "status"), "refreshTime"),
            f"{name} has never refreshed",
        )
        return spec

    def test_garage_tls_synced(self) -> None:
        self.check_tls_sync("garage")

    def test_headlamp_tls_synced(self) -> None:
        self.check_tls_sync("headlamp")

    def check_tls_sync(self, namespace: str) -> None:
        name = f"{namespace}-tls"
        spec = self.external_secret(namespace, name, name)
        extract = authority.field(self.single_entry(spec, "dataFrom"), "extract")
        self.assertIn(
            authority.field(extract, "key"),
            load_consumers(install.SCOPE)[name].read,
        )
        target = authority.field(spec, "target")
        self.assertEqual(
            authority.field(authority.field(target, "template"), "type"),
            "kubernetes.io/tls",
        )

    def check_garage_server_secret(self, entry: str, key: str) -> None:
        spec = self.external_secret("garage", f"garage-{entry}", "garage-server")
        mapping = self.single_entry(spec, "data")
        self.assertEqual(authority.field(mapping, "secretKey"), key)
        remote = authority.field(mapping, "remoteRef")
        self.assertEqual(authority.field(remote, "key"), f"backup/garage/{entry}")
        self.assertEqual(authority.field(remote, "property"), "value")

    def test_garage_rpc_secret_synced(self) -> None:
        self.check_garage_server_secret("rpc-secret", "rpcSecret")

    def test_garage_admin_token_synced(self) -> None:
        self.check_garage_server_secret("admin-token", "adminToken")

    def test_garage_server_ready(self) -> None:
        server = self.read("-n", "garage", "statefulset/garage")
        spec = authority.field(server, "spec")
        status = authority.field(server, "status")
        self.assertEqual(authority.field(spec, "replicas"), 1)
        self.assertIsInstance(status, dict)
        self.assertEqual(
            cast(dict[str, object], status).get("readyReplicas", 0),
            1,
            "Garage must have one ready replica",
        )
        self.assertEqual(
            authority.field(status, "currentRevision"),
            authority.field(status, "updateRevision"),
            "Garage rollout is incomplete",
        )
        chart = install.SCOPE / "helm/charts/garage"
        version = yaml.safe_load((chart / "Chart.yaml").read_text())["appVersion"]
        digest = yaml.safe_load((chart / "values.yaml").read_text())["imageDigest"]
        pod = self.read("-n", "garage", "pod/garage-0")
        container = self.single_entry(authority.field(pod, "spec"), "containers")
        self.assertEqual(
            authority.field(container, "image"),
            f"docker.io/dxflrs/garage:{version}@{digest}",
            "Garage pod image differs from the chart pin",
        )

    def test_garage_storage_bound(self) -> None:
        for name in ("garage-meta", "garage-data"):
            claim = self.read("-n", "garage", f"pvc/{name}")
            spec = authority.field(claim, "spec")
            status = authority.field(claim, "status")
            self.assertEqual(authority.field(status, "phase"), "Bound", name)
            self.assertEqual(
                authority.field(spec, "storageClassName"), "backup-zfs-retain", name
            )
            self.assertEqual(
                authority.field(spec, "accessModes"), ["ReadWriteOnce"], name
            )
            requests = authority.field(authority.field(spec, "resources"), "requests")
            self.assertEqual(
                authority.field(authority.field(status, "capacity"), "storage"),
                authority.field(requests, "storage"),
                f"{name} capacity differs from its request",
            )

    def test_garage_service_internal_s3_only(self) -> None:
        self.check_garage_service("garage", 3900, "s3")

    def check_garage_service(self, name: str, number: int, target: str) -> None:
        service = self.read("-n", "garage", f"service/{name}")
        spec = authority.field(service, "spec")
        self.assertEqual(authority.field(spec, "type"), "ClusterIP")
        self.assertFalse(cast(dict[str, object], spec).get("externalIPs"))
        self.assertEqual(
            authority.field(spec, "selector"), {"app.kubernetes.io/name": "garage"}
        )
        port = self.single_entry(spec, "ports")
        self.assertEqual(authority.field(port, "port"), number)
        self.assertEqual(authority.field(port, "targetPort"), target)
        self.assertEqual(authority.field(port, "protocol"), "TCP")

    def test_garage_ingress_routes_https_to_s3_only(self) -> None:
        self.check_https_ingress("garage", GARAGE_HOST, 3900)

    def test_headlamp_ingress_routes_https_to_headlamp(self) -> None:
        self.check_https_ingress("headlamp", HEADLAMP_HOST, 80)

    def test_garage_admin_routes_only_ui_and_v2(self) -> None:
        self.check_garage_service("garage-admin", 3903, "admin")
        self.check_https_ingress(
            "garage",
            GARAGE_ADMIN_HOST,
            3903,
            name="garage-admin",
            paths={
                "/": "Exact",
                "/favicon.ico": "Exact",
                "/favicon.svg": "Exact",
                "/ui/": "Prefix",
                "/v2/": "Prefix",
            },
        )

    def check_https_ingress(
        self,
        namespace: str,
        host: str,
        port: int,
        *,
        name: str | None = None,
        paths: dict[str, str] | None = None,
    ) -> None:
        name = name or namespace
        ingress = self.read("-n", namespace, f"ingress/{name}")
        metadata = authority.field(ingress, "metadata")
        annotations = authority.field(metadata, "annotations")
        for key, value in (("entrypoints", "websecure"), ("tls", "true")):
            annotation = f"traefik.ingress.kubernetes.io/router.{key}"
            self.assertEqual(authority.field(annotations, annotation), value)
        spec = authority.field(ingress, "spec")
        self.assertEqual(authority.field(spec, "ingressClassName"), "traefik")
        self.assertNotIn("defaultBackend", cast(dict[str, object], spec))
        self.assertEqual(
            self.single_entry(spec, "tls"),
            {"hosts": [host], "secretName": f"{namespace}-tls"},
        )
        rule = self.single_entry(spec, "rules")
        self.assertEqual(authority.field(rule, "host"), host)
        actual = authority.field(authority.field(rule, "http"), "paths")
        self.assertIsInstance(actual, list)
        self.assertCountEqual(
            cast(list[object], actual),
            [
                {
                    "path": path,
                    "pathType": kind,
                    "backend": {"service": {"name": name, "port": {"number": port}}},
                }
                for path, kind in (paths or {"/": "Prefix"}).items()
            ],
        )

    def test_garage_admin_https_requires_login_and_excludes_internal_routes(
        self,
    ) -> None:
        for path, status in (
            ("/", 302),
            ("/ui/", 200),
            ("/v2/GetClusterStatus", 403),
            ("/health", 404),
            ("/metrics", 404),
            ("/v1/status", 404),
            ("/v0/status", 404),
        ):
            connection = http.client.HTTPSConnection(GARAGE_ADMIN_HOST, timeout=10)
            try:
                connection.request("GET", path)
                with connection.getresponse() as response:
                    self.assertEqual(
                        response.status, status, f"Unexpected response for {path}"
                    )
                    if path == "/":
                        self.assertEqual(response.getheader("Location"), "/ui/")
                    elif path == "/ui/":
                        self.assertTrue(
                            b"<title>Garage Web Admin</title>" in response.read(4096),
                            "Expected Garage sign-in page",
                        )
            except (OSError, http.client.HTTPException):
                raise AssertionError(
                    f"https://{GARAGE_ADMIN_HOST}{path} failed DNS, TLS or HTTP validation"
                ) from None
            finally:
                connection.close()

    def test_garage_https_denies_anonymous_s3_access(self) -> None:
        connection = http.client.HTTPSConnection(GARAGE_HOST, timeout=10)
        try:
            connection.request("GET", "/")
            with connection.getresponse() as response:
                self.assertEqual(response.status, 403, "Expected HTTP 403 from Garage")
                error = ET.fromstring(response.read(4096))
                self.assertTrue(
                    error.tag == "Error"
                    and error.findtext("Code") == "AccessDenied"
                    and error.findtext("Region") == "garage",
                    "Expected the Garage S3 AccessDenied response",
                )
        except (OSError, http.client.HTTPException, ET.ParseError):
            raise AssertionError(
                f"https://{GARAGE_HOST}/ failed DNS, TLS, HTTP or S3 XML validation"
            ) from None
        finally:
            connection.close()

    def test_headlamp_deployment_ready(self) -> None:
        deployment = self.read("-n", "headlamp", "deployment/headlamp")
        spec = authority.field(deployment, "spec")
        status = authority.field(deployment, "status")
        self.assertEqual(authority.field(spec, "replicas"), 1)
        self.assertEqual(
            authority.field(status, "observedGeneration"),
            authority.field(authority.field(deployment, "metadata"), "generation"),
        )
        for field in ("replicas", "updatedReplicas", "availableReplicas"):
            self.assertEqual(authority.field(status, field), 1, field)
        pod = authority.field(authority.field(spec, "template"), "spec")
        self.assertEqual(authority.field(pod, "serviceAccountName"), "headlamp")

    def test_headlamp_service_internal_http_only(self) -> None:
        service = self.read("-n", "headlamp", "service/headlamp")
        spec = authority.field(service, "spec")
        self.assertEqual(authority.field(spec, "type"), "ClusterIP")
        self.assertFalse(cast(dict[str, object], spec).get("externalIPs"))
        port = self.single_entry(spec, "ports")
        self.assertEqual(authority.field(port, "port"), 80)
        self.assertEqual(authority.field(port, "targetPort"), "http")
        self.assertEqual(authority.field(port, "protocol"), "TCP")

    def test_headlamp_https_serves_its_page(self) -> None:
        connection = http.client.HTTPSConnection(HEADLAMP_HOST, timeout=10)
        try:
            connection.request("GET", "/")
            with connection.getresponse() as response:
                self.assertEqual(
                    response.status, 200, "Expected HTTP 200 from Headlamp"
                )
                self.assertTrue(
                    response.headers.get_content_type() == "text/html",
                    "Expected the Headlamp HTML page",
                )
        except (OSError, http.client.HTTPException):
            raise AssertionError(
                f"https://{HEADLAMP_HOST}/ failed DNS, TLS or HTTP validation"
            ) from None
        finally:
            connection.close()

    def test_headlamp_viewer_permissions(self) -> None:
        viewer = self.read("-n", "headlamp", "serviceaccount/headlamp-viewer")
        self.assertIs(authority.field(viewer, "automountServiceAccountToken"), False)
        # Include the viewer's group grants when checking effective access.
        for verb, resource, scope, allowed in (
            ("list", "nodes", "--all-namespaces", True),
            ("list", "pods", "--all-namespaces", True),
            ("get", "secrets", "--namespace=headlamp", False),
            ("list", "secrets", "--namespace=garage", False),
            ("patch", "deployments.apps", "--namespace=headlamp", False),
        ):
            command = [
                self.kubectl,
                "--kubeconfig",
                f"/proc/self/fd/{self.fd}",
                "auth",
                "can-i",
                verb,
                resource,
                scope,
                *VIEWER_ARGS,
            ]
            result = subprocess.run(
                command, pass_fds=(self.fd,), timeout=15, capture_output=True
            )
            # A failed API call must never count as a denial.
            answer = result.stdout.strip().split(b" - ", 1)[0]
            self.assertTrue(
                (result.returncode, answer) == ((0, b"yes") if allowed else (1, b"no")),
                f"Expected viewer {verb} {resource} {scope} to be "
                + ("allowed" if allowed else "denied"),
            )

    def test_openbao_reader_token_grants(self) -> None:
        for reader in load_consumers(install.SCOPE).values():
            name = reader.service_account
            namespace = reader.namespace
            account = self.read("-n", namespace, f"serviceaccount/{name}")
            self.assertIs(
                authority.field(account, "automountServiceAccountToken"), False
            )
            role = self.read("-n", namespace, f"role/{name}")
            self.assertEqual(
                self.single_entry(role, "rules"),
                {
                    "apiGroups": [""],
                    "resources": ["serviceaccounts/token"],
                    "resourceNames": [name],
                    "verbs": ["create"],
                },
                f"Unexpected token grant for {namespace}/{name}",
            )
            binding = self.read("-n", namespace, f"rolebinding/{name}")
            self.assertEqual(
                authority.field(binding, "roleRef"),
                {
                    "apiGroup": "rbac.authorization.k8s.io",
                    "kind": "Role",
                    "name": name,
                },
            )
            self.assertEqual(
                self.single_entry(binding, "subjects"),
                {
                    "kind": "ServiceAccount",
                    "namespace": "external-secrets",
                    "name": "external-secrets",
                },
            )
