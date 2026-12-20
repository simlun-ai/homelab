"""Verify that ZFS key delivery is scoped and checks the encrypted mount."""

import json
import os
import stat
import unittest
from pathlib import Path
from unittest.mock import patch

import zfs_key
import zfs_key_install as delivery
import zfs_key_receiver as receiver
from homelab.talos import maintenance

TEST_KEY = b"0123456789abcdef0123456789abcdef"


class ZFSKeyDeliveryTests(unittest.TestCase):
    def test_delivery_checks_backup_mount_before_streaming_key(self) -> None:
        scope = "backup"
        image = maintenance.python_image(zfs_key.ROOT / "clusters" / scope)
        key = zfs_key.key_for(scope)
        with (
            patch.object(delivery.subprocess, "run") as run,
            patch.object(zfs_key.ZFSKeyRecord, "recover") as recover,
        ):

            def recover_after_check(unwrap: str) -> bytes:
                self.assertEqual(unwrap, "/unwrap")
                self.assertEqual(run.call_args.args[0][-2:], ["check", "backup"])
                return TEST_KEY

            recover.side_effect = recover_after_check
            delivery.deliver(
                scope, "/kubectl", b"fixture kubeconfig", "/unwrap", image, key
            )

        calls = run.call_args_list
        pod = json.loads(calls[1].kwargs["input"])
        self.assertEqual(pod["spec"]["nodeName"], "backup-cp1")
        self.assertEqual(pod["spec"]["containers"][0]["image"], image)
        self.assertEqual(
            pod["spec"]["volumes"][0]["hostPath"]["path"], "/var/lib/backup-zfs/keys"
        )
        self.assertFalse(pod["spec"]["automountServiceAccountToken"])
        install = calls[-2]
        self.assertEqual(install.args[0][-2:], ["install", "backup"])
        self.assertIn("-i", install.args[0])
        self.assertEqual(install.kwargs["input"], TEST_KEY)
        self.assertNotIn(TEST_KEY.decode(), " ".join(install.args[0]))
        self.assertIn("delete", calls[-1].args[0])

    def test_receiver_requires_the_matching_encrypted_mount(self) -> None:
        info = os.stat_result(
            (stat.S_IFDIR | 0o700, 0, os.makedev(253, 1), 1, 0, 0, 0, 0, 0, 0)
        )
        for scope, mount_scope in (
            ("trust", "trust"),
            ("backup", "backup"),
            ("backup", "trust"),
        ):
            with (
                self.subTest(scope=scope, mount_scope=mount_scope),
                patch.object(receiver.os, "fstat", return_value=info),
                patch.object(
                    Path,
                    "read_text",
                    side_effect=[
                        "CRYPT-LUKS2-fixture-luks2-EPHEMERAL\n",
                        f"25 20 253:1 /lib/{mount_scope}-zfs/keys /key-directory rw - xfs /dev/dm-1 rw\n",
                    ],
                ),
            ):
                if scope == mount_scope:
                    receiver.check_mount(5, scope)
                else:
                    with self.assertRaisesRegex(ValueError, "intended EPHEMERAL mount"):
                        receiver.check_mount(5, scope)
