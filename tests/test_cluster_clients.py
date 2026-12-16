"""Check scoped Kubernetes commands without touching a cluster or a YubiKey."""

import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cluster_clients as clients


class ClusterClients(unittest.TestCase):
    def test_scoped_clients_pass_only_the_selected_kubeconfig(self) -> None:
        self.assertIs(clients.LOADERS["trust"], clients.trust_clients.get_kubeconfig)
        self.assertIs(
            clients.LOADERS["backup"], clients.backup_talos_install.get_kubeconfig
        )
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def load(path: Path) -> bytes:
                self.assertEqual(path, root)
                print("credential progress")
                return b"fixture"

            binary = root / "lab-east/bin/kubectl"
            binary.parent.mkdir(parents=True)
            binary.write_text(
                "#!/bin/sh\nset -eu\n"
                'test "$1" = --kubeconfig\n'
                'test "$(cat "$2")" = fixture\n'
                'test "$3" = get && test "$4" = pods\n'
                'test "$5" = "two words"\nexit 17\n'
            )
            binary.chmod(0o700)
            with (
                patch.object(clients, "CLUSTERS", root),
                patch.dict(clients.LOADERS, {"lab-east": load}),
                redirect_stdout(StringIO()) as output,
                redirect_stderr(StringIO()) as progress,
            ):
                self.assertEqual(
                    clients.kubectl("lab-east", root, 'get pods "two words"'), 17
                )
            self.assertEqual(output.getvalue(), "")
            self.assertIn("credential progress", progress.getvalue())

    def test_bad_arguments_need_no_credentials(self) -> None:
        with patch.object(clients, "get_kubeconfig") as recover:
            for args in ("", "get '"):
                with self.assertRaises(ValueError):
                    clients.kubectl("backup", Path("/dev/shm"), args)
            recover.assert_not_called()
        with self.assertRaisesRegex(ValueError, "No Kubernetes client"):
            clients.get_kubeconfig("unknown", Path("/dev/shm"))

    def test_make_selects_scope_and_preserves_literal_arguments(self) -> None:
        with TemporaryDirectory() as directory:
            python = Path(directory) / "bin/python"
            python.parent.mkdir()
            python.write_text('#!/bin/sh\nprintf "%s\\n" "$@" "$KUBECTL_ARGS"\n')
            python.chmod(0o700)
            args = "get pods -o go-template='{{range $item := .items}}{{$item.metadata.name}}{{end}}'"
            for cluster in ("trust", "backup"):
                result = subprocess.check_output(
                    [
                        "make",
                        "-s",
                        "-C",
                        clients.CLUSTERS / cluster,
                        "kubectl",
                        "PYTHON=true",
                        f"HSM_VENV={directory}",
                        f"KUBECTL_ARGS={args}",
                    ],
                    text=True,
                ).splitlines()
                self.assertEqual(result[result.index("--scope") + 1], cluster)
                self.assertEqual(result[-1], args)
