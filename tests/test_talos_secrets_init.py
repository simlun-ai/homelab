"""First enrollment uses the same scoped authority as subsequent recovery."""

import subprocess
import sys
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cluster_clients as clients
import talos_secrets_init as init
from homelab.talos import bootstrap


def checked_tool(path: Path, label: str) -> str:
    if path.name != label or not path.is_absolute():
        raise ValueError(f"Unexpected executable for {label}")
    return str(path)


class TalosEnrollmentTests(unittest.TestCase):
    def test_make_selects_the_local_cluster_and_checks_talosctl(self) -> None:
        for cluster in ("trust", "backup"):
            with self.subTest(cluster=cluster):
                plan = subprocess.check_output(
                    ["make", "-n", "-C", clients.CLUSTERS / cluster, "secrets-init"],
                    text=True,
                )
                self.assertLess(
                    plan.index("check --tool talosctl"),
                    plan.index("talos_secrets_init.py"),
                )
                self.assertIn(f'--scope "{cluster}"', plan)
                self.assertNotIn("homelab-unwrap", plan)
                self.assertNotIn("install-config-apply", plan)

    def test_enrollment_uses_pinned_version_and_wraps_only_over_stdin(self) -> None:
        for cluster in ("trust", "backup"):
            scope = clients.CLUSTERS / cluster
            profile = clients.profile_for(cluster)
            output = StringIO()
            with (
                self.subTest(cluster=cluster),
                patch.object(
                    sys, "argv", ["talos_secrets_init.py", "--scope", cluster]
                ),
                patch.object(bootstrap, "harden") as harden,
                patch.object(bootstrap, "require_private_repository") as check,
                patch.object(init.os.path, "lexists", return_value=False),
                patch.object(bootstrap, "executable", side_effect=checked_tool),
                patch.object(
                    bootstrap, "capture_bundle", return_value=b"disposable"
                ) as generate,
                patch.object(
                    bootstrap, "hsm_progress_terminal", return_value=nullcontext(19)
                ),
                patch.object(bootstrap.subprocess, "run") as wrap,
                redirect_stdout(output),
                redirect_stderr(output),
            ):
                self.assertEqual(init.main(), 0)
                harden.assert_called_once_with()
                check.assert_called_once_with(root=clients.ROOT, record=profile.record)
                generate.assert_called_once_with(
                    [
                        str(scope / "bin/talosctl"),
                        "gen",
                        "secrets",
                        "--talos-version",
                        bootstrap.cluster_version("talos", scope),
                        "--output-file",
                        "-",
                    ],
                    timeout=60,
                )
                wrap.assert_called_once()
                argv = wrap.call_args.args[0]
                self.assertEqual(
                    argv[0], str(Path(sys.executable).with_name("homelab-wrap"))
                )
                self.assertEqual(argv[argv.index("--key-id") + 1], profile.key_id)
                self.assertEqual(argv[argv.index("--output") + 1], str(profile.record))
                self.assertIn("--stdin", argv)
                self.assertEqual(wrap.call_args.kwargs["input"], b"disposable")
                self.assertEqual(wrap.call_args.kwargs["stderr"], 19)
                self.assertNotIn("disposable", " ".join(argv) + output.getvalue())

    def test_existing_record_or_dangling_link_stops_before_generation(self) -> None:
        with TemporaryDirectory() as directory:
            for cluster in ("trust", "backup"):
                record = Path(directory) / cluster
                profile = replace(clients.profile_for(cluster), record=record)
                record.write_text("existing")
                with (
                    self.subTest(cluster=cluster),
                    patch.dict(clients.PROFILES, {cluster: profile}),
                    patch.object(bootstrap, "require_private_repository"),
                    patch.object(bootstrap, "generate_secrets") as generate,
                    patch.object(bootstrap, "wrap_bundle") as wrap,
                ):
                    with self.assertRaisesRegex(
                        bootstrap.PreflightError, "already exists"
                    ):
                        init.enroll(cluster)
                    self.assertEqual(record.read_text(), "existing")
                    record.unlink()
                    record.symlink_to("missing")
                    with self.assertRaisesRegex(
                        bootstrap.PreflightError, "already exists"
                    ):
                        init.enroll(cluster)
                    generate.assert_not_called()
                    wrap.assert_not_called()

    def test_missing_executable_stops_before_generation(self) -> None:
        with (
            TemporaryDirectory() as directory,
            patch.object(clients, "CLUSTERS", Path(directory)),
            patch.object(bootstrap, "require_private_repository"),
            patch.object(init.os.path, "lexists", return_value=False),
            patch.object(bootstrap, "generate_secrets") as generate,
        ):
            with self.assertRaisesRegex(
                bootstrap.PreflightError, "talosctl: an existing absolute executable"
            ):
                init.enroll("trust")
            generate.assert_not_called()

    def test_failed_preflight_suppresses_private_details(self) -> None:
        output = StringIO()
        with (
            patch.object(sys, "argv", ["talos_secrets_init.py", "--scope", "backup"]),
            patch.object(bootstrap, "harden"),
            patch.object(
                bootstrap,
                "require_private_repository",
                side_effect=ValueError("sensitive-marker"),
            ),
            patch.object(bootstrap, "generate_secrets") as generate,
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            self.assertEqual(init.main(), 1)
            generate.assert_not_called()
        self.assertIn("enrollment failed", output.getvalue())
        self.assertNotIn("sensitive-marker", output.getvalue())

    def test_wrap_failure_never_reports_success_or_child_output(self) -> None:
        output = StringIO()
        with (
            patch.object(sys, "argv", ["talos_secrets_init.py", "--scope", "trust"]),
            patch.object(bootstrap, "harden"),
            patch.object(bootstrap, "require_private_repository"),
            patch.object(init.os.path, "lexists", return_value=False),
            patch.object(bootstrap, "executable", side_effect=checked_tool),
            patch.object(bootstrap, "generate_secrets", return_value=b"disposable"),
            patch.object(
                bootstrap, "hsm_progress_terminal", return_value=nullcontext(19)
            ),
            patch.object(
                bootstrap, "wrap_bundle", side_effect=RuntimeError("sensitive-marker")
            ),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            self.assertEqual(init.main(), 1)
        self.assertNotIn("record created", output.getvalue())
        self.assertNotIn("sensitive-marker", output.getvalue())
