"""Reconcile disposable full configurations without connecting to a node."""

import io
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest.mock import call, patch

import yaml

from homelab.talos import bootstrap, config, reconcile

COMMAND = ["/talosctl", "--talosconfig", "/proc/self/fd/7"]
NODE = b"spec: {uuid: REGISTERED}"
MIRROR = b"spec: {diskID: md127}"
LIVE = """version: v1alpha1
machine: {token: old-sensitive-value}
cluster: {secret: unchanged, adminKubeconfig: {certLifetime: 1h0m0s}}
---
apiVersion: v1alpha1
kind: KubeNodeConfig
taints: {node-role.kubernetes.io/control-plane: NoSchedule}
"""
DESIRED = b"""version: v1alpha1
machine: {token: new-sensitive-value}
cluster: {secret: unchanged, adminKubeconfig: {certLifetime: 8h0m0s}}
---
apiVersion: v1alpha1
kind: KubeNodeConfig
"""


def report(machine: str) -> bytes:
    return yaml.safe_dump({"spec": machine}).encode()


class NativeApplyTests(unittest.TestCase):
    def test_authenticated_no_reboot_apply_keeps_config_off_command_line(self) -> None:
        for preview in (True, False):
            with self.subTest(preview=preview), patch.object(subprocess, "run") as run:
                config.reconcile_machine(COMMAND, 7, DESIRED, preview=preview)
                client_fd, machine_fd = run.call_args.kwargs["pass_fds"]
                self.assertEqual(client_fd, 7)
                self.assertEqual(
                    run.call_args.args[0],
                    [
                        *COMMAND,
                        "apply-config",
                        "--mode=no-reboot",
                        "--file",
                        f"/proc/self/fd/{machine_fd}",
                        *(["--dry-run"] if preview else []),
                    ],
                )
                self.assertEqual(run.call_args.kwargs["stdout"], subprocess.DEVNULL)
                self.assertEqual(run.call_args.kwargs["stderr"], subprocess.DEVNULL)
                with self.assertRaises(OSError):
                    os.fstat(machine_fd)


class ReconcileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.read = self.enterContext(patch.object(bootstrap, "capture_bundle"))
        self.validate = self.enterContext(patch.object(config, "validate_machine"))
        self.apply = self.enterContext(patch.object(config, "reconcile_machine"))

    def reconcile(self, *, preview: bool = False) -> None:
        reconcile.run(
            COMMAND, 7, DESIRED, cluster="Example", uuid="registered", preview=preview
        )

    def test_preview_identifies_changes_without_printing_credentials(self) -> None:
        self.read.side_effect = [NODE, MIRROR, report(LIVE)]
        self.reconcile(preview=True)
        self.validate.assert_called_once_with(COMMAND[0], DESIRED)
        self.apply.assert_called_once_with(COMMAND, 7, DESIRED, preview=True)
        self.assertEqual(
            self.output.getvalue().splitlines()[1:],
            [
                "  Update cluster.adminKubeconfig.certLifetime",
                "  Update machine/cluster.machine",
                "  Remove node-role.kubernetes.io/control-plane: NoSchedule from KubeNodeConfig",
            ],
        )

    def test_other_cluster_drift_is_never_reported_as_only_lifetime(self) -> None:
        changes = reconcile.config_changes(
            LIVE.replace("unchanged", "changed"), DESIRED
        )
        self.assertIn("Update machine/cluster.cluster", changes)
        self.assertNotIn("Update cluster.adminKubeconfig.certLifetime", changes)

    def test_rejects_empty_or_duplicate_documents(self) -> None:
        for live in ("", LIVE + "---\n" + LIVE):
            with self.subTest(live=live), self.assertRaises(ValueError):
                reconcile.config_changes(live, DESIRED)

    def test_rejects_unknown_hardware_non_mirror_or_incomplete_live_config(
        self,
    ) -> None:
        for responses in (
            [b"spec: {uuid: other}"],
            [NODE, b"spec: {diskID: sda}"],
            [NODE, MIRROR, b"spec: {}"],
        ):
            with self.subTest(responses=responses):
                self.read.side_effect = responses
                with self.assertRaises(bootstrap.PreflightError):
                    self.reconcile()
        self.apply.assert_not_called()

    def test_apply_skips_identical_config(self) -> None:
        self.read.side_effect = [NODE, MIRROR, report(DESIRED.decode())]
        self.reconcile()
        self.apply.assert_not_called()

    def test_failed_dry_run_blocks_apply(self) -> None:
        self.read.side_effect = [NODE, MIRROR, report(LIVE)]
        self.apply.side_effect = subprocess.CalledProcessError(1, COMMAND)
        with self.assertRaises(subprocess.CalledProcessError):
            self.reconcile()
        self.apply.assert_called_once_with(COMMAND, 7, DESIRED, preview=True)

    def test_apply_runs_dry_run_first_and_reads_back(self) -> None:
        self.read.side_effect = [NODE, MIRROR, report(LIVE), report(DESIRED.decode())]
        self.reconcile()
        self.assertEqual(
            self.apply.call_args_list,
            [
                call(COMMAND, 7, DESIRED, preview=True),
                call(COMMAND, 7, DESIRED, preview=False),
            ],
        )
        self.assertEqual(self.read.call_count, 4)
        self.read.assert_called_with(
            [*COMMAND, "get", "machineconfig", "v1alpha1", "-o", "yaml"],
            timeout=20,
            pass_fds=(7,),
        )

    def test_apply_fails_on_remaining_drift(self) -> None:
        self.read.side_effect = [NODE, MIRROR, report(LIVE), report(LIVE)]
        with self.assertRaisesRegex(bootstrap.PreflightError, "still differs"):
            self.reconcile()
