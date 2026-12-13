"""Verify Backup's LocalPV settings and rehearsal order with public fixtures."""

import json
import unittest
from unittest.mock import patch

import yaml

import backup_localpv as localpv


class BackupLocalPVTests(unittest.TestCase):
    def test_scoped_resources_match_the_smoke_check(self) -> None:
        namespace, storage = yaml.safe_load_all(localpv.MANIFEST.read_text())
        self.assertEqual(namespace["metadata"]["name"], localpv.NAMESPACE)
        self.assertEqual(storage["metadata"]["name"], localpv.CLASS)
        values = yaml.safe_load(localpv.VALUES.read_text())
        for component in ("zfsController", "zfsNode"):
            self.assertEqual(
                values[component]["nodeSelector"],
                {"kubernetes.io/hostname": localpv.NODE},
            )
        pin = json.loads(localpv.PIN.read_text())
        self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$")
        replies = [
            storage,
            {"spec": {"drivers": [{"name": localpv.DRIVER}]}},
            {"status": {"numberReady": 1}},
            {"status": {"availableReplicas": 1}},
        ]
        with patch.object(localpv.Kubectl, "get", side_effect=replies):
            localpv.check_driver(localpv.Kubectl("/kubectl", 7))
        storage["reclaimPolicy"] = "Delete"
        with (
            patch.object(localpv.Kubectl, "get", return_value=storage),
            self.assertRaisesRegex(ValueError, "unexpected reclaimPolicy"),
        ):
            localpv.check_driver(localpv.Kubectl("/kubectl", 7))

    def test_rehearsal_checks_both_datasets_again_after_release(self) -> None:
        volumes = [
            ("pvc-meta", "backup-data/pvc-meta"),
            ("pvc-data", "backup-data/pvc-data"),
        ]
        with (
            patch.object(localpv, "check_driver"),
            patch.object(localpv.Kubectl, "create"),
            patch.object(localpv.Kubectl, "run") as run,
            patch.object(localpv, "volume_for_claim", side_effect=volumes),
            patch.object(localpv, "check_datasets") as check,
        ):
            localpv.rehearse(localpv.Kubectl("/kubectl", 7), "fixture")
        self.assertEqual(
            [call.args[1] for call in check.call_args_list],
            [[dataset for _, dataset in volumes], [dataset for _, dataset in volumes]],
        )
        commands = [call.args for call in run.call_args_list]
        self.assertEqual(
            [args[2] for args in commands if args[0] == "wait"],
            ["pv/pvc-meta", "pv/pvc-data"],
        )
        self.assertIn(("delete", "namespace"), [args[:2] for args in commands])
        self.assertFalse(any(args[:2] == ("delete", "pv") for args in commands))
