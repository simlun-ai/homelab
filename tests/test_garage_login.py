"""Check Garage sign-in without contacting Backup or handling live tokens."""

import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

import cluster_clients as clients
import login_token

ARGS = ["login_token", "--service", "garage", "--scope", "backup"]
TOKEN = b"a" * 24 + b"." + b"b" * 43


class GarageLogin(unittest.TestCase):
    def test_backup_target_checks_tools(self) -> None:
        command = subprocess.check_output(
            ["make", "-n", "-C", clients.CLUSTERS / "backup", "garage-login-token"],
            text=True,
        )
        self.assertIn("check --tool talosctl", command)
        self.assertIn("check --tool kubectl", command)
        self.assertIn("/scripts/login_token.py", command)
        self.assertIn("--service garage --scope backup", command)

    def test_only_one_complete_token_reaches_the_pipe(self) -> None:
        for response, expected in (
            (TOKEN + b"\n", TOKEN),
            (b"partial", b""),
            (TOKEN + b"\nextra", b""),
        ):
            read, write = os.pipe()
            with (
                os.fdopen(read, "rb") as result,
                os.fdopen(write, "w") as pipe,
                redirect_stdout(pipe),
                redirect_stderr(StringIO()) as progress,
                patch.object(sys, "argv", ARGS),
                patch.object(clients.bootstrap, "harden") as harden,
                patch.object(clients.bootstrap, "executable", return_value="/kubectl"),
                patch.object(
                    clients, "get_kubeconfig", return_value=b"fixture"
                ) as load,
                patch.object(
                    clients.bootstrap, "capture_bundle", return_value=response
                ) as issue,
            ):
                self.assertEqual(login_token.main(), 0 if expected else 1)
                harden.assert_called_once()
                self.assertEqual(load.call_args.args[0], "backup")
                (fd,) = issue.call_args.kwargs["pass_fds"]
                command = issue.call_args.args[0]
                self.assertEqual(
                    command[:-1],
                    [
                        "/kubectl",
                        "--kubeconfig",
                        f"/proc/self/fd/{fd}",
                        "-n",
                        "garage",
                        "exec",
                        "garage-0",
                        "--",
                        "/garage",
                        "admin-token",
                        "create",
                        "--expires-in",
                        "1h",
                        "--quiet",
                    ],
                )
                self.assertRegex(command[-1], r"^garage-ui-[a-f0-9]{20}$")
                self.assertIn(command[-1], progress.getvalue())
                self.assertNotIn(response.decode(), progress.getvalue())
                pipe.close()
                self.assertEqual(result.read(), expected)

    def test_rejects_regular_output_and_other_clusters_before_recovery(self) -> None:
        with (
            open(os.devnull, "w") as output,
            redirect_stdout(output),
            redirect_stderr(StringIO()),
            patch.object(clients, "get_kubeconfig") as recover,
        ):
            with patch.object(sys, "argv", ARGS):
                self.assertEqual(login_token.main(), 1)
            with (
                patch.object(sys, "argv", [*ARGS[:-1], "trust"]),
                self.assertRaises(SystemExit),
            ):
                login_token.main()
            recover.assert_not_called()
