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

    def test_certificate_requires_confirmed_publication_to_garage(self) -> None:
        ready = {"conditions": [{"type": "Ready", "status": "True"}]}
        spec: dict[str, object] = {
            "dnsNames": ["s3.k8s-aux.simlun.se"],
            "issuerRef": {"name": "letsencrypt-production"},
        }
        check = cluster_services.ClusterServices(
            "test_certificates_published", TrustSession()
        )
        key = "workload-kv/backup/garage/tls"
        inventory = Inventory((), {key: load_inventory().openbao[key]})
        self.enterContext(
            patch.object(cluster_services, "load_inventory", return_value=inventory)
        )

        def verify(live_spec: dict[str, object], path: str) -> None:
            cert = {"spec": live_spec, "status": ready}
            push: dict[str, object] = {
                "status": {
                    **ready,
                    "syncedPushSecrets": {"SecretStore/openbao": {path: {}}},
                }
            }
            with patch.object(
                TrustSession, "get", side_effect=[cert, {"status": ready}, push]
            ) as get:
                check.test_certificates_published()
                get.assert_any_call(
                    "-n", "cert-backup-garage", "certificate.cert-manager.io/endpoint"
                )

        verify(spec, "backup/garage/tls")
        with self.assertRaisesRegex(AssertionError, "publication"):
            verify(spec, "other/tls")
        for change in (
            {"issuerRef": {"name": "letsencrypt-staging"}},
            {"dnsNames": ["other.test"]},
        ):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                verify(spec | change, "backup/garage/tls")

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
            check = cluster_services.ClusterServices(
                "test_coredns_ready", TrustSession()
            )
            with self.assertRaisesRegex(AssertionError, "pending rollout"):
                check.test_coredns_ready()

    def test_lan_checks_still_run_without_operational_credentials(self) -> None:
        output = StringIO()
        with (
            patch.object(
                lan_endpoints.LanEndpoints,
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
