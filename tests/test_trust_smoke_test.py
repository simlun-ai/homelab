"""Offline regression checks for Trust smoke test decisions and reporting."""

import sys
import unittest
from contextlib import ExitStack, redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "clusters/trust/smoke-tests")
)
import cluster_services  # noqa: E402
import lan_endpoints  # noqa: E402
import talos_and_kubernetes  # noqa: E402
from openbao_backups import SCHEDULED_AT, scheduled_job_result  # noqa: E402
from run_smoke_tests import run_checks  # noqa: E402
from smoke_support import TrustSession  # noqa: E402

import cluster_clients  # noqa: E402
from homelab.secret_inventory import Inventory, load_inventory  # noqa: E402
from homelab.talos import bootstrap  # noqa: E402

NOW = datetime(2026, 12, 12, 10, tzinfo=UTC)
CRONJOB: dict[str, object] = {
    "metadata": {"uid": "current"},
    "spec": {"suspend": False},
}


def job(
    hours_ago: int, result: str, *, uid: str = "current", scheduled: bool = True
) -> dict[str, object]:
    return {
        "metadata": {
            "annotations": {
                SCHEDULED_AT: (NOW - timedelta(hours=hours_ago)).isoformat()
            }
            if scheduled
            else {},
            "ownerReferences": [{"kind": "CronJob", "uid": uid, "controller": True}],
        },
        "status": {"conditions": [{"type": result, "status": "True"}]},
    }


class ScheduledJobTests(unittest.TestCase):
    def test_passes_a_recent_completed_job_during_the_next_run(self) -> None:
        jobs = [job(0, "Running"), job(24, "Complete")]
        self.assertEqual(
            scheduled_job_result(CRONJOB, jobs, NOW),
            "24.0h since scheduled start",
        )

    def test_manual_success_does_not_hide_scheduled_failure(self) -> None:
        jobs = [
            job(1, "Complete", scheduled=False),
            job(6, "Failed"),
            job(24, "Complete"),
        ]
        with self.assertRaisesRegex(AssertionError, "Latest scheduled Job failed"):
            scheduled_job_result(CRONJOB, jobs, NOW)

    def test_missing_current_cronjob_history_fails(self) -> None:
        with self.assertRaisesRegex(AssertionError, "No finished Job"):
            scheduled_job_result(CRONJOB, [job(2, "Complete", uid="replaced")], NOW)

    def test_stale_success_fails(self) -> None:
        with self.assertRaisesRegex(AssertionError, "freshness window"):
            scheduled_job_result(CRONJOB, [job(28, "Complete")], NOW)

    def test_suspended_cronjob_fails(self) -> None:
        suspended = CRONJOB | {"spec": {"suspend": True}}
        with self.assertRaisesRegex(AssertionError, "CronJob is suspended"):
            scheduled_job_result(suspended, [job(2, "Complete")], NOW)


class RuntimeSmokeTests(unittest.TestCase):
    def test_cert_manager_requires_a_populated_dns_token(self) -> None:
        check = cluster_services.InfrastructureServices(
            "test_cert_manager_ready", TrustSession()
        )
        ready = {"status": {"conditions": [{"type": "Ready", "status": "True"}]}}
        with (
            patch.object(check, "workloads_ready"),
            patch.object(TrustSession, "get", return_value=ready),
            patch.object(TrustSession, "kubectl", return_value=b"present") as query,
        ):
            check.test_cert_manager_ready()
            query.assert_called_once_with(
                "get",
                "-n",
                "cert-manager",
                "secret/trust-cert-manager-cloudflare",
                "-o",
                'go-template={{if index .data "api-token"}}present{{end}}',
            )
            query.return_value = b""
            with self.assertRaisesRegex(AssertionError, "Missing cert-manager"):
                check.test_cert_manager_ready()

    def test_one_talos_client_supplies_kubernetes_credentials(self) -> None:
        with (
            ExitStack() as stack,
            patch.object(bootstrap, "harden"),
            patch.object(bootstrap, "executable", return_value="/talosctl"),
            patch.object(
                cluster_clients, "get_talos_client", return_value=b"talos"
            ) as issue,
            patch.object(
                cluster_clients, "kubeconfig_from_talos_client", return_value=b"kube"
            ) as kubeconfig,
            patch.object(bootstrap, "capture_bundle", return_value=b"ok") as run,
            redirect_stdout(StringIO()),
        ):
            session = TrustSession()
            session.connect(stack, Path("/dev/shm"))
            self.assertEqual(session.kubectl("get", "--raw=/readyz"), b"ok")
            self.assertEqual(session.talos("read", "/proc/mdstat"), b"ok")
            issue.assert_called_once_with("trust", Path("/dev/shm"))
            kubeconfig.assert_called_once_with("trust", session.talos_fd)
            self.assertEqual(
                run.call_args_list[0].kwargs["pass_fds"],
                (session.kube_fd, session.cache_fd),
            )
            self.assertEqual(
                run.call_args_list[1].kwargs["pass_fds"], (session.talos_fd,)
            )

    def test_certificates_require_publication_to_their_own_keys(self) -> None:
        ready = {"conditions": [{"type": "Ready", "status": "True"}]}
        check = cluster_services.WorkloadServices(
            "test_certificates_published", TrustSession()
        )
        entries = load_inventory().openbao
        keys = ("workload-kv/backup/garage/tls", "workload-kv/backup/headlamp/tls")
        inventory = Inventory((), {key: entries[key] for key in keys})
        self.enterContext(
            patch.object(cluster_services, "load_inventory", return_value=inventory)
        )

        def publication(
            host: str,
            path: str,
            issuer: str = "letsencrypt-production",
            *extra_names: str,
        ) -> list[object]:
            return [
                {
                    "spec": {
                        "dnsNames": [host, *extra_names],
                        "issuerRef": {"name": issuer},
                    },
                    "status": ready,
                },
                {"status": ready},
                {
                    "status": {
                        **ready,
                        "syncedPushSecrets": {"SecretStore/openbao": {path: {}}},
                    }
                },
            ]

        s3 = "s3.k8s-aux.simlun.se"
        garage = publication(
            s3,
            "backup/garage/tls",
            "letsencrypt-production",
            "garage.k8s-aux.simlun.se",
        )
        with (
            patch.object(
                TrustSession, "get", side_effect=publication(s3, "backup/garage/tls")
            ),
            self.assertRaises(AssertionError),
        ):
            check.test_certificates_published()
        host, path = "headlamp-backup.k8s-aux.simlun.se", "backup/headlamp/tls"
        with patch.object(
            TrustSession, "get", side_effect=garage + publication(host, path)
        ) as get:
            check.test_certificates_published()
            for service in ("garage", "headlamp"):
                get.assert_any_call(
                    "-n",
                    f"cert-backup-{service}",
                    "certificate.cert-manager.io/endpoint",
                )

        for wrong in (
            publication(host, "backup/garage/tls"),
            publication(host, path, "letsencrypt-staging"),
            publication("other.test", path),
        ):
            with (
                self.subTest(wrong=wrong),
                patch.object(TrustSession, "get", side_effect=garage + wrong),
                self.assertRaises(AssertionError),
            ):
                check.test_certificates_published()

    def test_degraded_raid_fails(self) -> None:
        mdstat = b"md127 : active raid1 sda[0]\n  100 blocks [2/1] [U_]\n"
        with patch.object(TrustSession, "talos", return_value=mdstat):
            check = talos_and_kubernetes.TalosAndKubernetes(
                "test_os_raid1_has_two_healthy_members", TrustSession()
            )
            with self.assertRaisesRegex(AssertionError, "healthy two-member"):
                check.test_os_raid1_has_two_healthy_members()

    def test_ready_replicas_from_an_old_rollout_fail(self) -> None:
        response = {
            "kind": "Deployment",
            "metadata": {"name": "coredns", "generation": 2},
            "spec": {"replicas": 1},
            "status": {
                "readyReplicas": 1,
                "updatedReplicas": 1,
                "observedGeneration": 1,
            },
        }
        with patch.object(TrustSession, "get", return_value=response):
            check = cluster_services.InfrastructureServices(
                "test_coredns_ready", TrustSession()
            )
            with self.assertRaisesRegex(AssertionError, "pending rollout"):
                check.test_coredns_ready()

    def test_suites_separate_bootstrap_kms_from_trust_workloads(self) -> None:
        # Without clients the protected checks fail, but each LAN probe still runs.
        with (
            patch.object(
                lan_endpoints.WorkloadEndpoints,
                "https_get",
                return_value=b'{"initialized":true,"sealed":false}',
            ) as https,
            patch.object(lan_endpoints.LanEndpoints, "grpc_tls_ready") as grpc,
            redirect_stdout(StringIO()) as first,
        ):
            infra = run_checks(TrustSession(), "infrastructure")
            self.assertEqual(infra.testsRun, 14)
            https.assert_not_called()
            grpc.assert_called_once_with("kms.k8s-aux.simlun.se")
            grpc.reset_mock()
            with redirect_stdout(StringIO()) as second:
                workload = run_checks(TrustSession(), "workload")
            self.assertEqual(workload.testsRun, 11)
            grpc.assert_called_once_with("kms-backup.k8s-aux.simlun.se")
            with redirect_stdout(StringIO()) as combined:
                full = run_checks(TrustSession())
        self.assertEqual(full.testsRun, 25)
        self.assertIn("metrics server reports node usage", first.getvalue())
        self.assertIn("external secrets ready", second.getvalue())
        self.assertIn("latest scheduled backup", second.getvalue())
        self.assertEqual(combined.getvalue(), first.getvalue() + second.getvalue())
        self.assertEqual(len(set(combined.getvalue().splitlines())), 25)

    def test_lan_checks_still_run_without_operational_credentials(self) -> None:
        output = StringIO()
        with (
            patch.object(
                lan_endpoints.WorkloadEndpoints,
                "https_get",
                return_value=b'{"initialized":true,"sealed":false}',
            ),
            patch.object(lan_endpoints.LanEndpoints, "grpc_tls_ready"),
            redirect_stdout(output),
        ):
            result = run_checks(TrustSession())
        self.assertFalse(result.wasSuccessful())
        self.assertIn("FAIL  TalosAndKubernetes /", output.getvalue())
        self.assertIn(
            "PASS  LanEndpoints / openbao initialized and unsealed", output.getvalue()
        )
        self.assertIn("FAIL  OpenBaoBackups /", output.getvalue())
