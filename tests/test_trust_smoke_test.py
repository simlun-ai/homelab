"""Offline regression checks for Trust smoke test decisions and reporting."""

import unittest
from contextlib import ExitStack, redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import trust_smoke_test as smoke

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
                smoke.SCHEDULED_AT: (NOW - timedelta(hours=hours_ago)).isoformat()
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
            smoke.scheduled_job_result(CRONJOB, jobs, NOW),
            "24.0h since scheduled start",
        )

    def test_manual_success_does_not_hide_scheduled_failure(self) -> None:
        jobs = [
            job(1, "Complete", scheduled=False),
            job(6, "Failed"),
            job(24, "Complete"),
        ]
        with self.assertRaisesRegex(AssertionError, "Latest scheduled Job failed"):
            smoke.scheduled_job_result(CRONJOB, jobs, NOW)

    def test_missing_current_cronjob_history_fails(self) -> None:
        with self.assertRaisesRegex(AssertionError, "No finished Job"):
            smoke.scheduled_job_result(
                CRONJOB, [job(2, "Complete", uid="replaced")], NOW
            )

    def test_stale_success_fails(self) -> None:
        with self.assertRaisesRegex(AssertionError, "freshness window"):
            smoke.scheduled_job_result(CRONJOB, [job(28, "Complete")], NOW)

    def test_suspended_cronjob_fails(self) -> None:
        suspended = CRONJOB | {"spec": {"suspend": True}}
        with self.assertRaisesRegex(AssertionError, "CronJob is suspended"):
            smoke.scheduled_job_result(suspended, [job(2, "Complete")], NOW)


class RuntimeSmokeTests(unittest.TestCase):
    def test_one_talos_client_supplies_kubernetes_credentials(self) -> None:
        with (
            ExitStack() as stack,
            patch.object(smoke.tofu.recovery.secrets, "harden"),
            patch.object(
                smoke.tofu, "get_talos_client", return_value=b"talos"
            ) as issue,
            patch.object(
                smoke.tofu, "kubeconfig_from_talos_client", return_value=b"kube"
            ) as kubeconfig,
            patch.object(
                smoke.tofu.recovery.secrets, "capture_bundle", return_value=b"ok"
            ) as run,
            redirect_stdout(StringIO()),
        ):
            session = smoke.TrustSession()
            session.connect(stack, Path("/dev/shm"))
            self.assertEqual(session.kubectl("get", "--raw=/readyz"), b"ok")
            self.assertEqual(session.talos("read", "/proc/mdstat"), b"ok")
            issue.assert_called_once_with(Path("/dev/shm"))
            kubeconfig.assert_called_once_with(session.talos_fd)
            self.assertEqual(
                run.call_args_list[0].kwargs["pass_fds"],
                (session.kube_fd, session.cache_fd),
            )
            self.assertEqual(
                run.call_args_list[1].kwargs["pass_fds"], (session.talos_fd,)
            )

    def test_degraded_raid_fails(self) -> None:
        mdstat = b"md127 : active raid1 sda[0]\n  100 blocks [2/1] [U_]\n"
        with patch.object(smoke.TrustSession, "talos", return_value=mdstat):
            check = smoke.TalosAndKubernetes(
                "test_os_raid1_has_two_healthy_members", smoke.TrustSession()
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
        with patch.object(smoke.TrustSession, "get", return_value=response):
            check = smoke.ClusterServices("test_coredns_ready", smoke.TrustSession())
            with self.assertRaisesRegex(AssertionError, "pending rollout"):
                check.test_coredns_ready()

    def test_lan_checks_still_run_without_operational_credentials(self) -> None:
        output = StringIO()
        with (
            patch.object(
                smoke.LanEndpoints,
                "https_get",
                return_value=b'{"initialized":true,"sealed":false}',
            ),
            patch.object(smoke.LanEndpoints, "grpc_tls_ready"),
            redirect_stdout(output),
        ):
            result = smoke.run_checks(smoke.TrustSession())
        self.assertFalse(result.wasSuccessful())
        self.assertIn("FAIL  TalosAndKubernetes /", output.getvalue())
        self.assertIn(
            "PASS  LanEndpoints / openbao initialized and unsealed", output.getvalue()
        )
        self.assertIn("FAIL  OpenBaoBackups /", output.getvalue())
