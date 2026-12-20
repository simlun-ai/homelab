"""Publish disposable state files to a local bare Git repository."""

import base64
import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import tofu
import tofu_publish
import tofu_roots
from tofu_key import StateScope


def state(scope: StateScope, serial: int, lineage: str = "fixture") -> bytes:
    meta = json.dumps({"external_data": {"key_id": scope.key_id}}).encode()
    return json.dumps(
        {
            "serial": serial,
            "lineage": lineage,
            "encryption_version": "v0",
            "encrypted_data": "dGVzdA==",
            "meta": {
                f"key_provider.external.{scope.cluster}": base64.b64encode(
                    meta
                ).decode()
            },
        }
    ).encode()


class PublishTests(unittest.TestCase):
    def git(self, *args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def setUp(self) -> None:
        root = Path(self.enterContext(TemporaryDirectory()))
        self.repo = root / "state"
        self.repo.mkdir()
        remote = str(root / "origin.git")
        self.enterContext(patch.object(tofu, "STATE_REPO", self.repo))
        self.enterContext(patch.object(tofu_publish, "ORIGINS", {remote}))
        self.git("init", "--bare", "-b", "main", remote)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Operator")
        self.git("config", "user.email", "operator@example.invalid")
        self.git("remote", "add", "origin", remote)
        self.scope = StateScope("backup", "infrastructure")
        self.path = self.repo / "backup-infrastructure.tfstate"
        self.path.write_bytes(state(self.scope, 7))
        self.git("add", self.path.name)
        self.git("commit", "-m", "Initial state")
        self.git("push", "origin", "main")
        self.path.write_bytes(state(self.scope, 9))

    def test_make_targets_select_scope_and_pass_literal_message(self) -> None:
        python = self.repo / "bin/python"
        python.parent.mkdir()
        python.write_text('#!/bin/sh\necho "$5"\necho "$MESSAGE"\n')
        python.chmod(0o700)
        message = "Record Backup's $state (ESO)"
        for scope in tofu_roots.PROFILES:
            target = "tofu-workload" if scope.kind == "workload" else "tofu"
            output = subprocess.check_output(
                [
                    "make",
                    "--no-print-directory",
                    "-C",
                    tofu.ROOT / "clusters" / scope.cluster,
                    f"{target}-state-publish",
                    f"HOMELAB_VENV={self.repo}",
                    f"MESSAGE={message}",
                ],
                text=True,
            )
            self.assertEqual(output.splitlines(), [str(scope), message])

    def test_only_selected_state_is_published(self) -> None:
        (self.repo / "other").touch()
        self.git("add", "other")
        self.path.with_suffix(".tfstate.backup").touch()
        message = "Record Backup's ESO state"
        tofu_publish.publish(self.scope, message)
        self.assertEqual(self.git("log", "-1", "--format=%s", "origin/main"), message)
        self.assertEqual(
            self.git("diff", "--name-only", "HEAD^", "origin/main"), self.path.name
        )
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "other")

    def test_backup_workload_publishes_separately_from_infrastructure(self) -> None:
        scope = StateScope("backup", "workload")
        path = self.repo / "backup-workload.tfstate"
        path.write_bytes(state(self.scope, 9))
        with self.assertRaisesRegex(ValueError, "key ID"):
            tofu_publish.publish(scope)
        path.write_bytes(state(scope, 1))
        tofu_publish.publish(scope)
        self.assertEqual(
            self.git("diff", "--name-only", "HEAD^", "origin/main"), path.name
        )
        self.assertEqual(self.git("diff", "--name-only"), self.path.name)

    def test_first_workload_state_uses_default_message(self) -> None:
        scope = StateScope("trust", "workload")
        tofu.state_path(scope).write_bytes(state(scope, 1))
        tofu_publish.publish(scope)
        self.assertEqual(
            self.git("log", "-1", "--format=%s", "origin/main"),
            "Update Trust workload state",
        )

    def test_invalid_state_stops_before_staging(self) -> None:
        for data in (
            b'{"resources":[]}',
            state(StateScope("trust", "workload"), 9),
            state(self.scope, 9, "unrelated"),
            state(self.scope, 7),
            state(self.scope, 6),
        ):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                tofu_publish.publish(self.scope)
            self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
            self.assertEqual(
                self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/main")
            )

    def test_refuses_wrong_branch_push_destination_or_unpublished_history(self) -> None:
        self.git("switch", "-c", "other")
        with self.assertRaisesRegex(ValueError, "main"):
            tofu_publish.publish(self.scope)
        self.git("switch", "main")
        self.git("remote", "set-url", "--push", "origin", "/wrong")
        with self.assertRaisesRegex(ValueError, "origin"):
            tofu_publish.publish(self.scope)
        self.git("config", "--unset", "remote.origin.pushurl")
        self.git("commit", "--allow-empty", "-m", "Unpublished")
        with self.assertRaisesRegex(ValueError, "differs"):
            tofu_publish.publish(self.scope)
