"""Check scoped Kubernetes commands without touching a cluster or a YubiKey."""

import os
import subprocess
import sys
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cluster_clients as clients


class ClusterClients(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.dict(os.environ))
        os.environ.pop(clients.session.MARKER, None)

    def test_fresh_clients_use_registered_identity_and_one_touch(self) -> None:
        ram = Path("/dev/shm")

        def executable(path: Path, label: str) -> str:
            self.assertEqual(path.name, label)
            return str(path)

        for cluster, node in (("trust", "10.10.0.10"), ("backup", "10.10.0.15")):
            record = (
                clients.ROOT / "secrets/wrapped" / f"{cluster}-talos-bootstrap.json"
            )
            talosctl = str(clients.CLUSTERS / cluster / "bin/talosctl")
            with (
                self.subTest(cluster=cluster),
                patch.dict(
                    os.environ, {"KUBECONFIG": "/ambient", "TALOSCONFIG": "/ambient"}
                ),
                patch.object(clients.bootstrap, "require_private_repository") as check,
                patch.object(
                    clients.bootstrap,
                    "executable",
                    side_effect=executable,
                ),
                patch.object(
                    clients.bootstrap,
                    "hsm_progress_terminal",
                    return_value=nullcontext(7),
                ),
                patch.object(
                    clients.bootstrap, "recover_bundle", return_value=b"bundle"
                ) as recover,
                patch.object(
                    clients.authority, "talos_ca", return_value=(b"ca", b"key")
                ) as ca,
                patch.object(
                    clients.credentials, "issue", return_value=b"client"
                ) as issue,
                patch.object(
                    clients.bootstrap,
                    "capture_bundle",
                    return_value=f"spec: {{uuid: {clients.backup.NODE_UUID}}}".encode(),
                ) as query,
                patch.object(
                    clients.config, "kubernetes_client", return_value=b"kube"
                ) as fetch,
                redirect_stdout(StringIO()),
            ):
                self.assertEqual(clients.get_kubeconfig(cluster, ram), b"kube")
            check.assert_called_once_with(root=clients.ROOT, record=record)
            recover.assert_called_once_with(
                str(Path(sys.executable).with_name("homelab-unwrap")),
                record=record,
                key_id=f"homelab/v1/{cluster}/talos/bootstrap/r1",
                stderr=7,
            )
            ca.assert_called_once_with(b"bundle")
            issue.assert_called_once_with(
                talosctl, b"ca", b"key", ram, context=cluster, node=node
            )
            fetch.assert_called_once()
            command, fd = fetch.call_args.args
            self.assertEqual(
                command,
                [
                    talosctl,
                    "--talosconfig",
                    f"/proc/self/fd/{fd}",
                    "--endpoints",
                    node,
                    "--nodes",
                    node,
                ],
            )
            with self.assertRaises(OSError):
                os.fstat(fd)
            if cluster == "backup":
                query.assert_called_once_with(
                    [*command, "get", "systeminformation", "-o", "yaml"],
                    timeout=20,
                    pass_fds=(fd,),
                )
            else:
                query.assert_not_called()

    def test_wrong_backup_hardware_stops_before_kubeconfig_fetch(self) -> None:
        with (
            patch.object(clients.bootstrap, "executable", return_value="/talosctl"),
            patch.object(
                clients.bootstrap, "capture_bundle", return_value=b"spec: {uuid: other}"
            ),
            patch.object(clients.config, "kubernetes_client") as fetch,
            self.assertRaisesRegex(clients.bootstrap.PreflightError, "Backup UUID"),
        ):
            clients.kubeconfig_from_talos_client("backup", 7)
        fetch.assert_not_called()

    def test_unregistered_cluster_and_unsafe_ram_stop_before_touch(self) -> None:
        with (
            patch.object(clients.bootstrap, "require_private_repository") as check,
            patch.object(clients.bootstrap, "executable", return_value="/talosctl"),
            patch.object(
                clients.credentials,
                "ram_directory",
                side_effect=ValueError("unsafe RAM"),
            ),
            patch.object(clients.bootstrap, "recover_bundle") as recover,
        ):
            for load in (clients.get_talos_client, clients.get_kubeconfig):
                with self.assertRaisesRegex(ValueError, "No client profile"):
                    load("unknown", Path("/dev/shm"))
            check.assert_not_called()
            with self.assertRaisesRegex(ValueError, "unsafe RAM"):
                clients.get_talos_client("trust", Path("/unsafe"))
            recover.assert_not_called()

    def test_scoped_clients_pass_only_the_selected_kubeconfig(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def load(cluster: str, path: Path) -> bytes:
                self.assertEqual(cluster, "lab-east")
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
                patch.object(clients, "get_kubeconfig", side_effect=load),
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
                        f"HOMELAB_VENV={directory}",
                        f"KUBECTL_ARGS={args}",
                    ],
                    text=True,
                ).splitlines()
                self.assertEqual(result[result.index("--scope") + 1], cluster)
                self.assertEqual(result[-1], args)
