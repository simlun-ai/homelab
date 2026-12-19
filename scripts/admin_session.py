"""Start the operator's interactive shell with one pair of cluster admin clients."""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clusters.common import tooling

import cluster_clients as clients
from homelab.talos import bootstrap, config, credentials, session


def prepare(cluster: str, root: Path, directory: Path) -> int:
    """Finish issuance and validation before handing file paths to the shell."""
    profile = clients.profile_for(cluster)
    talos = clients.get_talos_client(cluster, root)
    with config.memory_file(talos) as fd:
        kube = clients.kubeconfig_from_talos_client(cluster, fd)
    pair = session.validate(talos, kube, cluster, profile.node, profile.endpoint)
    credentials.write_file(directory / "talosconfig", talos)
    credentials.write_file(directory / "kubeconfig", kube)
    credentials.write_file(
        directory / "session.json", json.dumps({"cluster": cluster}).encode()
    )
    return int(pair.expires_at.timestamp())


def launch(cluster: str, root: Path) -> int:
    if session.MARKER in os.environ:
        raise bootstrap.PreflightError("Open another terminal for a separate session")
    name = tooling.admin_shell()
    shell = shutil.which(name)
    if not shell:
        raise bootstrap.PreflightError(
            f"Missing {name}; run make -C clusters/{cluster} tools"
        )
    # A new interactive shell should inherit the operator's environment, but
    # subsequent Make invocations must be independent of this Make target.
    env = os.environ.copy()
    for key in ("MAKEFLAGS", "MAKELEVEL", "MFLAGS", "MAKEOVERRIDES"):
        env.pop(key, None)
    startup = Path(__file__).resolve().with_suffix(".sh")
    files = [startup]
    if name == "bash":
        flags = ["--rcfile", str(startup)]
    else:
        flags = []
        if "ZDOTDIR" in env:
            env["HOMELAB_USER_ZDOTDIR"] = env["ZDOTDIR"]
        zsh = startup.parent / "admin-shell"
        files.extend([zsh / ".zshenv", zsh / ".zshrc"])
    if not all(path.is_file() for path in files):
        raise bootstrap.PreflightError("Missing admin shell startup files")

    with ExitStack() as stack:
        path, _ = stack.enter_context(credentials.ram_directory(root))
        directory = path.resolve(strict=True)
        if name == "zsh":
            # System-wide compinit may write .zcompdump before our .zshrc runs.
            zdotdir = stack.enter_context(
                TemporaryDirectory(prefix="homelab-zsh-", dir=directory.parent)
            )
            for source in files:
                shutil.copyfile(source, Path(zdotdir) / source.name)
            env["ZDOTDIR"] = zdotdir
        expires = prepare(cluster, root, path)
        # Select the clients for startup plugins too. The rc hook restores
        # these paths if the user's profile sets another cluster by default.
        env[session.MARKER] = str(directory)
        env.update(
            KUBECONFIG=str(directory / "kubeconfig"),
            TALOSCONFIG=str(directory / "talosconfig"),
            SHELL=shell,
            HOMELAB_VENV=sys.prefix,
            RAM_ROOT=str(directory.parent),
            HOMELAB_SESSION_DIR=str(directory),
            HOMELAB_SESSION_BIN=str(clients.CLUSTERS / cluster / "bin"),
            HOMELAB_SESSION_CLUSTER=cluster,
            HOMELAB_SESSION_EXPIRES=str(expires),
        )
        return subprocess.run(
            [shell, *flags, "-i"], cwd=clients.ROOT, env=env, check=False
        ).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True, choices=clients.PROFILES)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        if not (sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty()):
            raise bootstrap.PreflightError("Run admin-session directly in a terminal")
        bootstrap.harden()
        os.umask(0o077)
        for sig in (signal.SIGHUP, signal.SIGTERM):
            signal.signal(sig, credentials.interrupted)
        return launch(args.scope, args.ram_root)
    except bootstrap.PreflightError as exc:
        print(f"Admin session preflight failed: {exc}", file=sys.stderr)
    except (Exception, KeyboardInterrupt):
        print(
            f"Admin session for {args.scope} failed or was interrupted.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
