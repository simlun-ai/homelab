"""Run the actual admin shells with disposable clients and a private terminal."""

import os
import pty
import select
import signal
import subprocess
import sys
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import admin_session as admin
from homelab.talos import bootstrap, session
from test_talos_session import kubeconfig, talosconfig


def fixture() -> int:
    import fcntl
    import termios

    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    cluster = sys.argv[2]
    now = datetime.now(UTC)
    with (
        patch.object(bootstrap, "harden"),
        patch.object(
            admin.clients, "get_talos_client", return_value=talosconfig(cluster, now)
        ) as issue,
        patch.object(
            admin.clients,
            "kubeconfig_from_talos_client",
            return_value=kubeconfig(cluster, now - timedelta(minutes=10, seconds=15)),
        ) as fetch,
    ):
        result = admin.main()
        issue.assert_called_once()
        fetch.assert_called_once()
        return result


class AdminSession(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory(dir="/dev/shm")))
        self.home = Path(self.enterContext(TemporaryDirectory(dir="/dev/shm")))
        self.enterContext(
            patch.dict(
                os.environ,
                HOME=str(self.home),
                KUBECONFIG="/ambient",
                TALOSCONFIG="/ambient",
                SSH_AUTH_SOCK="/agent",
            )
        )
        os.environ.pop("ZDOTDIR", None)
        os.environ.pop("HOMELAB_USER_ZDOTDIR", None)
        # Simulate workstation settings, including a conflicting cluster selection.
        profile = """
export HOMELAB_ADMIN_SESSION=/wrong KUBECONFIG=/wrong TALOSCONFIG=/wrong
export PATH="/user/bin:$PATH"
PS1='work $ '
alias show_workstation='echo settings=$SSH_AUTH_SOCK:$hook'
alias kubectl='echo wrong'
talosctl() { echo wrong; }
"""
        (self.home / ".bashrc").write_text(
            profile
            + """
HISTFILE=$HOME/bash_history
PROMPT_COMMAND='hook=ran'
"""
        )
        (self.home / ".zshenv").write_text('export ZDOTDIR="$HOME/dotfiles"\n')
        (self.home / "dotfiles").mkdir()
        (self.home / "dotfiles/.zshrc").write_text(
            profile
            + """
HISTFILE=$HOME/zsh_history
SAVEHIST=500
precmd() { hook=ran; }
"""
        )
        os.environ.pop(session.MARKER, None)

    def start(
        self, cluster: str, shell: str
    ) -> tuple[subprocess.Popen[bytes], int, Path]:
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        try:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    "from test_admin_session import fixture; raise SystemExit(fixture())",
                    "--scope",
                    cluster,
                    "--ram-root",
                    str(self.root),
                ],
                env={
                    **os.environ,
                    "PYTHONPATH": "scripts:tests",
                    "TERM": "dumb",
                    "ADMIN_SHELL": shell,
                },
                cwd=admin.clients.ROOT,
                start_new_session=True,
                stdin=slave,
                stdout=slave,
                stderr=slave,
            )
        finally:
            os.close(slave)
        self.addCleanup(process.wait, 5)
        self.addCleanup(process.kill)
        self.read_until(master, f"[{cluster},7h49m] work $ ")
        os.write(master, b'echo "session=$HOMELAB_ADMIN_SESSION;"\n')
        output = self.read_until(master, f"[{cluster},7h49m] work $ ")
        directory = Path(output.rsplit("session=", 1)[1].split(";")[0])
        self.assertEqual(directory.parent, self.root)
        return process, master, directory

    def read_until(self, fd: int, prompt: str) -> str:
        output = b""
        end = time.monotonic() + 10
        while prompt.encode() not in output:
            if not select.select([fd], [], [], max(0, end - time.monotonic()))[0]:
                self.fail(f"Timed out waiting for {prompt!r} in {output!r}")
            try:
                output += os.read(fd, 4096)
            except OSError:
                self.fail(f"Shell exited before {prompt!r} in {output!r}")
        return output.decode()

    def test_simultaneous_shells_and_expiry(self) -> None:
        bash = self.start("trust", "bash")
        zsh = self.start("backup", "zsh")
        self.assertNotEqual(bash[2], zsh[2])
        for cluster, (process, fd, directory) in (("trust", bash), ("backup", zsh)):
            profile = admin.clients.profile_for(cluster)
            with patch.dict(os.environ, {session.MARKER: str(directory)}):
                self.assertIsNotNone(
                    session.resolve(cluster, self.root, profile.node, profile.endpoint)
                )
            shell = "bash" if cluster == "trust" else "zsh"
            self.assertEqual(
                {p.name for p in directory.iterdir()},
                {"session.json", "kubeconfig", "talosconfig"},
            )
            os.write(
                fd,
                b'echo "venv=$HOMELAB_VENV paths=$HOME:$KUBECONFIG:$TALOSCONFIG:$PATH;"\n',
            )
            output = self.read_until(fd, f"[{cluster},7h49m] work $ ")
            self.assertIn(
                f"venv={sys.prefix} paths={self.home}:{directory}/kubeconfig:{directory}/talosconfig:{admin.clients.CLUSTERS / cluster / 'bin'}:/user/bin:",
                output,
            )
            os.write(fd, b"show_workstation; type kubectl talosctl\n")
            output = self.read_until(fd, f"[{cluster},7h49m] work $ ")
            self.assertIn("settings=/agent:ran", output)
            self.assertNotIn("wrong", output)
            self.assertNotIn("function", output)
            self.assertEqual(output.count(f"[{cluster},"), 1)
            # Interrupt a foreground command without ending the session.
            os.write(fd, b"""sh -c 'echo started; exec sleep 15'\n""")
            self.read_until(fd, "started\r\n")
            os.write(fd, b"\x03")
            self.read_until(fd, f"[{cluster},7h49m] work $ ")
            os.write(fd, b"date() { echo 9999999999; }\n")
            self.read_until(fd, f"[{cluster},expired] work $ ")
            os.write(fd, b'(false; exit); echo "subshell=$?"\n')
            output = self.read_until(fd, f"[{cluster},expired] work $ ")
            self.assertIn("subshell=1", output)
            os.write(fd, b"exit 7\n")
            self.assertEqual(process.wait(5), 7)
            self.assertFalse(directory.exists())
            history = (self.home / f"{shell}_history").read_text()
            self.assertIn("show_workstation", history)
            self.assertNotIn(str(directory), history)
        self.assertNotIn(session.MARKER, os.environ)
        self.assertEqual(os.environ["KUBECONFIG"], "/ambient")
        self.assertEqual(os.environ["TALOSCONFIG"], "/ambient")

    def test_plain_exit_after_failure_or_interrupt(self) -> None:
        for shell in ("bash", "zsh"):
            for command in (b"false", b"sh -c 'kill -INT $$'"):
                with self.subTest(shell=shell, command=command):
                    process, fd, directory = self.start("trust", shell)
                    os.write(fd, command + b"\n")
                    self.read_until(fd, "[trust,7h49m] work $ ")
                    os.write(fd, b"exit\n")
                    self.assertEqual(process.wait(5), 0)
                    self.assertFalse(directory.exists())

    def test_zsh_completion_cache_is_temporary(self) -> None:
        # Capture the ZDOTDIR used before the operator's .zshrc runs.
        (self.home / ".zshenv").write_text(
            'print -r -- "$_homelab_startup" > "$HOME/startup-dir"\n'
            'export ZDOTDIR="$HOME/dotfiles"\n'
        )
        process, fd, directory = self.start("trust", "zsh")
        startup = Path((self.home / "startup-dir").read_text().strip())
        self.assertEqual(startup.parent, self.root)
        self.assertNotEqual(startup, directory)
        # System-wide compinit may already have written this file.
        (startup / ".zcompdump").touch()
        os.write(fd, b"exit 0\n")
        self.assertEqual(process.wait(5), 0)
        self.assertFalse(startup.exists())
        self.assertFalse(directory.exists())

    def test_inherited_zdotdir_and_dynamic_prompt(self) -> None:
        dotfiles = self.home / "custom"
        dotfiles.mkdir()
        (dotfiles / ".zshrc").write_text("""
startup_client=$KUBECONFIG
precmd_functions+=(update_prompt)
update_prompt() { PS1='work $ '; }
""")
        with patch.dict(os.environ, ZDOTDIR=str(dotfiles)):
            process, fd, directory = self.start("trust", "zsh")
        os.write(fd, b'echo "startup=$ZDOTDIR:$startup_client;"\n')
        output = self.read_until(fd, "[trust,7h49m] work $ ")
        self.assertIn(f"startup={dotfiles}:{directory}/kubeconfig;", output)
        os.write(fd, b"exit 0\n")
        self.assertEqual(process.wait(5), 0)

    def test_signal_cleanup(self) -> None:
        for sig in (signal.SIGHUP, signal.SIGTERM):
            process, _, directory = self.start("backup", "bash")
            process.send_signal(sig)
            self.assertNotEqual(process.wait(5), 0)
            self.assertFalse(directory.exists())

    def test_reject_nested_or_unsupported_before_issuance(self) -> None:
        with patch.object(admin.clients, "get_talos_client") as issue:
            with (
                patch.dict(os.environ, {session.MARKER: ""}),
                self.assertRaises(bootstrap.PreflightError),
            ):
                admin.launch("backup", self.root)
            with (
                patch.dict(os.environ, ADMIN_SHELL="fish"),
                self.assertRaises(ValueError),
            ):
                admin.launch("backup", self.root)
            issue.assert_not_called()

    def test_cleanup_on_failed_start(self) -> None:
        now = datetime.now(UTC)
        with (
            patch.object(
                admin.clients,
                "get_talos_client",
                return_value=talosconfig("trust", now),
            ),
            patch.object(
                admin.clients,
                "kubeconfig_from_talos_client",
                return_value=kubeconfig("trust", now),
            ),
            patch.object(subprocess, "run", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            admin.launch("trust", self.root)
        self.assertEqual(list(self.root.iterdir()), [])
