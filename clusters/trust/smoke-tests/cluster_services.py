"""Check Trust's in-cluster services and production storage claims."""

from smoke_support import CLUSTER_NODE, TrustCase, condition, mapping, objects

import trust_cert_manager
import trust_certificates
from homelab.secret_inventory import Certificate, load_inventory


class ClusterServices(TrustCase):
    report_group = "ClusterServices"

    def workloads_ready(self, namespace: str, *resources: str) -> None:
        workloads = self.session.get("-n", namespace, *resources)
        items = (
            objects(workloads.get("items"))
            if workloads.get("kind") == "List"
            else [workloads]
        )
        self.assertTrue(items, f"No workloads found in {namespace}")
        for workload in items:
            spec = mapping(workload.get("spec"))
            status = mapping(workload.get("status"))
            meta = mapping(workload.get("metadata"))
            if workload.get("kind") == "DaemonSet":
                desired = status.get("desiredNumberScheduled")
                ready = status.get("numberReady")
                updated = status.get("updatedNumberScheduled")
            else:
                desired = spec.get("replicas", 1)
                ready = status.get("readyReplicas")
                updated = status.get("updatedReplicas")
            self.assertTrue(
                isinstance(desired, int)
                and desired > 0
                and ready == updated == desired
                and status.get("observedGeneration") == meta.get("generation"),
                f"{namespace}/{meta.get('name', 'workload')} has unready replicas or a pending rollout",
            )


class InfrastructureServices(ClusterServices):
    def test_coredns_ready(self) -> None:
        self.workloads_ready("kube-system", "deployment/coredns")

    def test_openebs_zfs_localpv_ready(self) -> None:
        self.workloads_ready("openebs-zfs", "deployment")
        self.workloads_ready("openebs-zfs", "daemonset")

    def test_metallb_controller_and_speaker_ready(self) -> None:
        self.workloads_ready(
            "metallb-system",
            "deployment/metallb-controller",
            "daemonset/metallb-speaker",
        )

    def test_cert_manager_ready(self) -> None:
        self.workloads_ready(
            "cert-manager",
            "deployment/cert-manager",
            "deployment/cert-manager-cainjector",
            "deployment/cert-manager-webhook",
        )
        present = self.session.kubectl(
            "get",
            "-n",
            trust_cert_manager.NAMESPACE,
            f"secret/{trust_cert_manager.SECRET}",
            "-o",
            'go-template={{if index .data "api-token"}}present{{end}}',
        )
        self.assertTrue(present == b"present", "Missing cert-manager DNS token")
        for issuer in ("letsencrypt-production", "letsencrypt-staging"):
            self.assertTrue(
                condition(self.session.get("clusterissuer", issuer), "Ready"),
                f"{issuer} is not Ready",
            )

    def test_metrics_server_reports_node_usage(self) -> None:
        self.assertTrue(
            self.session.kubectl("top", "node", CLUSTER_NODE, "--no-headers").split()[
                :1
            ]
            == [CLUSTER_NODE.encode()],
            f"No metrics returned for {CLUSTER_NODE}",
        )


class WorkloadServices(ClusterServices):
    def test_certificates_published(self) -> None:
        for cert in trust_certificates.publishers(load_inventory()):
            self.check_publication(cert)

    def check_publication(self, cert: Certificate) -> None:
        namespace = cert.publisher

        def ready(resource: str) -> dict[str, object]:
            result = self.session.get("-n", namespace, resource)
            self.assertTrue(
                condition(result, "Ready"), f"{namespace}/{resource} is not Ready"
            )
            return result

        spec = mapping(ready("certificate.cert-manager.io/endpoint").get("spec"))
        self.assertEqual(spec.get("dnsNames"), list(cert.dns_names))
        self.assertEqual(mapping(spec.get("issuerRef")).get("name"), cert.issuer)
        ready("secretstore.external-secrets.io/openbao")
        push = ready("pushsecret.external-secrets.io/endpoint")
        synced = mapping(mapping(push.get("status")).get("syncedPushSecrets"))
        self.assertTrue(
            cert.remote_key in mapping(synced.get("SecretStore/openbao")),
            f"ESO has not reported publication for {namespace}",
        )

    def test_external_secrets_ready(self) -> None:
        self.workloads_ready(
            "external-secrets",
            "deployment/external-secrets",
            "deployment/external-secrets-cert-controller",
            "deployment/external-secrets-webhook",
        )

    def test_zot_publisher_secret_synced(self) -> None:
        self.assertTrue(
            condition(
                self.session.get("-n", "zot", "externalsecret/zot-publisher"), "Ready"
            ),
            "zot/zot-publisher ExternalSecret is not Ready",
        )

    def retained_claim_bound(self, namespace: str, *resource: str) -> None:
        response = self.session.get("-n", namespace, *(resource or ("pvc",)))
        claims = (
            objects(response.get("items"))
            if response.get("kind") == "List"
            else [response]
        )
        self.assertTrue(
            any(
                mapping(claim.get("spec")).get("storageClassName") == "trust-zfs-retain"
                and mapping(claim.get("status")).get("phase") == "Bound"
                for claim in claims
            ),
            f"No bound trust-zfs-retain claim in {namespace}",
        )

    def test_openbao_retained_claim_bound(self) -> None:
        self.retained_claim_bound("openbao", "pvc/data-openbao-0")

    def test_zot_retained_claim_bound(self) -> None:
        self.retained_claim_bound("zot")
