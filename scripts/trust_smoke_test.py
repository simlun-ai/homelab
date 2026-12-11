"""Read-only smoke checks for the running Trust installation."""

import argparse
import http.client
import json
import re
import socket
import ssl
import subprocess
import sys
import unittest
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import TracebackType
from typing import cast

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_tofu as tofu  # noqa: E402

CLUSTER_NODE = "trust-cp1"
TIMEOUT = 8
# Daily schedules can be 25 hours apart across a clock change, with up to
# 30 minutes each for a late start and job execution.
MAX_SCHEDULE_AGE = timedelta(hours=27)
SCHEDULED_AT = "batch.kubernetes.io/cronjob-scheduled-timestamp"


def mapping(value: object) -> dict[str, object]:
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def objects(value: object) -> list[dict[str, object]]:
    return (
        [mapping(item) for item in cast(list[object], value)]
        if isinstance(value, list)
        else []
    )


def condition(resource: dict[str, object], name: str) -> bool:
    return any(
        item.get("type") == name and item.get("status") == "True"
        for item in objects(mapping(resource.get("status")).get("conditions"))
    )


def scheduled_job_result(
    cronjob: dict[str, object], jobs: list[dict[str, object]], now: datetime
) -> str:
    if mapping(cronjob.get("spec")).get("suspend") is True:
        raise AssertionError("CronJob is suspended")

    uid = mapping(cronjob.get("metadata")).get("uid")
    finished: list[tuple[datetime, bool]] = []
    for job in jobs:
        metadata = mapping(job.get("metadata"))
        timestamp = mapping(metadata.get("annotations")).get(SCHEDULED_AT)
        if (
            not isinstance(timestamp, str)
            or not uid
            or not any(
                owner.get("kind") == "CronJob"
                and owner.get("uid") == uid
                and owner.get("controller") is True
                for owner in objects(metadata.get("ownerReferences"))
            )
        ):
            continue
        failed = condition(job, "Failed")
        if failed or condition(job, "Complete"):
            finished.append((datetime.fromisoformat(timestamp), failed))

    if not finished:
        raise AssertionError("No finished Job from this CronJob")
    scheduled, failed = max(finished)
    age = now - scheduled
    age_text = f"{age.total_seconds() / 3600:.1f}h since scheduled start"
    if failed:
        raise AssertionError(f"Latest scheduled Job failed ({age_text})")
    if age < timedelta(0) or age > MAX_SCHEDULE_AGE:
        raise AssertionError(
            f"Latest scheduled Job is outside the freshness window ({age_text})"
        )
    return age_text


class TrustSession:
    def __init__(self) -> None:
        self.talos_fd: int | None = None
        self.kube_fd: int | None = None
        self.cache_fd: int | None = None

    def connect(self, stack: ExitStack, ram_root: Path) -> None:
        tofu.recovery.secrets.harden()
        self.talos_fd = stack.enter_context(
            tofu.recovery.config.memory_file(tofu.get_talos_client(ram_root))
        )
        _, self.cache_fd = stack.enter_context(
            tofu.recovery.credentials.ram_directory(ram_root)
        )
        self.kube_fd = stack.enter_context(
            tofu.recovery.config.memory_file(
                tofu.kubeconfig_from_talos_client(self.talos_fd)
            )
        )

    def read(self, tool: str, fds: tuple[int, ...], *args: str) -> bytes:
        try:
            return tofu.recovery.secrets.capture_bundle(
                [str(tofu.SCOPE / "bin" / tool), *args],
                timeout=TIMEOUT + 2,
                pass_fds=fds,
            )
        except (OSError, RuntimeError, ValueError):
            raise AssertionError(f"{tool} query failed or timed out") from None

    def talos(self, *args: str) -> bytes:
        if self.talos_fd is None:
            raise AssertionError("Trust Talos client unavailable")
        return self.read(
            "talosctl",
            (self.talos_fd,),
            "--talosconfig",
            f"/proc/self/fd/{self.talos_fd}",
            "--endpoints",
            tofu.NODE,
            "--nodes",
            tofu.NODE,
            *args,
        )

    def kubectl(self, *args: str) -> bytes:
        if self.kube_fd is None or self.cache_fd is None:
            raise AssertionError("Trust Kubernetes client unavailable")
        return self.read(
            "kubectl",
            (self.kube_fd, self.cache_fd),
            "--kubeconfig",
            f"/proc/self/fd/{self.kube_fd}",
            "--cache-dir",
            f"/proc/self/fd/{self.cache_fd}",
            f"--request-timeout={TIMEOUT}s",
            *args,
        )

    def get(self, *args: str) -> dict[str, object]:
        return mapping(json.loads(self.kubectl("get", *args, "-o", "json")))


class TrustCase(unittest.TestCase):
    def __init__(self, method: str, session: TrustSession) -> None:
        super().__init__(method)
        self.session = session
        self.detail = ""

    def encrypted_volume_ready(self, name: str) -> None:
        volume = mapping(
            yaml.safe_load(
                self.session.talos("get", "volumestatus", name, "-o", "yaml")
            )
        )
        spec = mapping(volume.get("spec"))
        self.assertTrue(
            spec.get("phase") == "ready" and spec.get("encryptionProvider") == "luks2",
            f"{name} must be ready with LUKS2",
        )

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


class TalosAndKubernetes(TrustCase):
    def test_state_volume_ready_with_luks2(self) -> None:
        self.encrypted_volume_ready("STATE")

    def test_ephemeral_volume_ready_with_luks2(self) -> None:
        self.encrypted_volume_ready("EPHEMERAL")

    def test_os_raid1_has_two_healthy_members(self) -> None:
        mdstat = self.session.talos("read", "/proc/mdstat").decode()
        self.assertTrue(
            re.search(r"(?m)^[^\n]*active raid1[^\n]*\n[^\n]*\[2/2\]\s+\[UU\]", mdstat)
            and not re.search(r"(?m)\b(?:recovery|resync|reshape)\s*=", mdstat),
            "Expected a healthy two-member RAID1 array",
        )

    def test_kubernetes_api_ready(self) -> None:
        self.assertTrue(
            self.session.kubectl("get", "--raw=/readyz").strip() == b"ok",
            "Expected /readyz to return ok",
        )

    def test_trust_node_ready(self) -> None:
        node = self.session.get("node", CLUSTER_NODE)
        self.assertTrue(condition(node, "Ready"), f"{CLUSTER_NODE} is not Ready")


class ClusterServices(TrustCase):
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
        for issuer in ("letsencrypt-production", "letsencrypt-staging"):
            self.assertTrue(
                condition(self.session.get("clusterissuer", issuer), "Ready"),
                f"{issuer} is not Ready",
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

    def test_openbao_retained_claim_bound(self) -> None:
        self.retained_claim_bound("openbao", "pvc/data-openbao-0")

    def test_zot_retained_claim_bound(self) -> None:
        self.retained_claim_bound("zot")

    def test_metrics_server_reports_node_usage(self) -> None:
        self.assertTrue(
            self.session.kubectl("top", "node", CLUSTER_NODE, "--no-headers").split()[
                :1
            ]
            == [CLUSTER_NODE.encode()],
            f"No metrics returned for {CLUSTER_NODE}",
        )


class LanEndpoints(TrustCase):
    def https_get(self, host: str, path: str, *, read_body: bool = False) -> bytes:
        connection = http.client.HTTPSConnection(host, timeout=TIMEOUT)
        try:
            connection.request("GET", path)
            with connection.getresponse() as response:
                self.assertEqual(
                    response.status,
                    200,
                    f"https://{host}{path} did not return HTTP 200",
                )
                return response.read(4096) if read_body else b""
        except (OSError, http.client.HTTPException):
            raise AssertionError(
                f"https://{host}{path} failed DNS, TLS or HTTP"
            ) from None
        finally:
            connection.close()

    def grpc_tls_ready(self, host: str) -> None:
        context = ssl.create_default_context()
        context.set_alpn_protocols(["h2"])
        try:
            with socket.create_connection((host, 443), timeout=TIMEOUT) as connection:
                with context.wrap_socket(connection, server_hostname=host) as tls:
                    self.assertTrue(
                        tls.selected_alpn_protocol() == "h2",
                        f"{host} did not negotiate HTTP/2",
                    )
        except OSError:
            raise AssertionError(f"{host}:443 failed DNS, connection or TLS") from None

    def test_openbao_initialized_and_unsealed(self) -> None:
        health = mapping(
            json.loads(
                self.https_get(
                    "bao.k8s-aux.simlun.se", "/v1/sys/health", read_body=True
                )
            )
        )
        self.assertTrue(
            health.get("initialized") is True and health.get("sealed") is False,
            "Expected production OpenBao to be initialized and unsealed",
        )

    def test_zot_serves_anonymous_registry_requests(self) -> None:
        self.https_get("registry.k8s-aux.simlun.se", "/v2/")

    def test_headlamp_serves_its_page(self) -> None:
        self.https_get("headlamp-trust.k8s-aux.simlun.se", "/")

    def test_backup_kms_accepts_tls_with_http2(self) -> None:
        self.grpc_tls_ready("kms-backup.k8s-aux.simlun.se")

    def test_trust_bootstrap_kms_accepts_tls_with_http2(self) -> None:
        # The coordinator's key window can stay locked during this TLS probe.
        self.grpc_tls_ready("kms.k8s-aux.simlun.se")


class OpenBaoBackups(TrustCase):
    def check_schedule(self, namespace: str, name: str) -> None:
        cronjob = self.session.get("-n", namespace, "cronjob", name)
        jobs = objects(self.session.get("-n", namespace, "jobs").get("items"))
        # The restore Job only succeeds after checking that the imported snapshot is sealed.
        self.detail = scheduled_job_result(cronjob, jobs, datetime.now(UTC))

    def test_latest_scheduled_backup_succeeded(self) -> None:
        self.check_schedule("openbao", "openbao-backup")

    def test_latest_scheduled_isolated_restore_succeeded(self) -> None:
        self.check_schedule("openbao-restore", "openbao-restore")


ErrorInfo = (
    tuple[type[BaseException], BaseException, TracebackType] | tuple[None, None, None]
)


class SmokeResult(unittest.TestResult):
    def report(self, status: str, test: unittest.TestCase, detail: str = "") -> None:
        group, method = test.id().rsplit(".", 2)[-2:]
        name = method.removeprefix("test_").replace("_", " ")
        suffix = f" ({detail})" if detail else ""
        print(f"{status}  {group} / {name}{suffix}", flush=True)

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self.report("PASS", test, test.detail if isinstance(test, TrustCase) else "")

    def addFailure(self, test: unittest.TestCase, err: ErrorInfo) -> None:
        super().addFailure(test, err)
        self.report("FAIL", test, str(err[1]))

    def addError(self, test: unittest.TestCase, err: ErrorInfo) -> None:
        super().addError(test, err)
        # Native responses and credential recovery errors may contain private data.
        self.report(
            "FAIL", test, f"Could not complete the check ({type(err[1]).__name__})"
        )


def run_checks(session: TrustSession) -> SmokeResult:
    checks = unittest.TestSuite(
        group(name, session)
        for group in (TalosAndKubernetes, ClusterServices, LanEndpoints, OpenBaoBackups)
        for name in unittest.defaultTestLoader.getTestCaseNames(group)
    )
    result = SmokeResult()
    checks.run(result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    session = TrustSession()
    with ExitStack() as stack:
        try:
            session.connect(stack, args.ram_root)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            print(
                "Trust client setup failed. Check the wrapped records, YubiKey, and Talos connection.",
                file=sys.stderr,
            )
        result = run_checks(session)
    passed = result.testsRun - len(result.failures) - len(result.errors)
    print(f"{passed}/{result.testsRun} checks passed")
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())
