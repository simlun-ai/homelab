"""Publish one encrypted OpenTofu state file from the single-writer checkout."""

import argparse
import base64
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tofu
from tofu_key import StateScope

REPOSITORY = "github.com/simlun-ai/homelab-opentofu-state"
ORIGINS = {
    prefix + suffix
    for prefix in (
        f"git@{REPOSITORY.replace('/', ':', 1)}",
        f"ssh://git@{REPOSITORY}",
        f"https://{REPOSITORY}",
    )
    for suffix in ("", ".git")
}


def envelope(data: bytes, scope: StateScope) -> tuple[str, int]:
    try:
        state = json.loads(data)
        lineage, serial = state["lineage"], state["serial"]
        meta = state["meta"]
        provider = f"key_provider.external.{scope.cluster}"
        if (
            set(state)
            == {"serial", "lineage", "encryption_version", "encrypted_data", "meta"}
            and state["encryption_version"] == "v0"
            and isinstance(lineage, str)
            and lineage
            and type(serial) is int
            and serial >= 0
            and isinstance(state["encrypted_data"], str)
            and base64.b64decode(state["encrypted_data"], validate=True)
            and set(meta) == {provider}
            and json.loads(base64.b64decode(meta[provider], validate=True))
            == {"external_data": {"key_id": scope.key_id}}
        ):
            return lineage, serial
    except (KeyError, TypeError, ValueError):
        pass
    raise ValueError("Invalid encrypted state envelope or wrong state key ID.")


def publish(scope: StateScope, message: str = "") -> None:
    path = tofu.state_path(scope)
    name = path.name
    label = f"{scope.cluster.title()} {scope.kind}"

    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", *args], cwd=path.parent, timeout=60)

    if git("branch", "--show-current").strip() != b"main":
        raise ValueError("Check out main in the state repository first.")
    for flags in ((), ("--push",)):
        if (
            git("remote", "get-url", "--all", *flags, "origin").decode().strip()
            not in ORIGINS
        ):
            raise ValueError("Expected the private homelab-opentofu-state origin.")
    if not path.is_file():
        raise ValueError(f"Missing {name}.")
    data = path.read_bytes()
    lineage, serial = envelope(data, scope)
    head = git("rev-parse", "HEAD").decode().strip()
    if git("ls-tree", "--name-only", head, "--", name):
        old_lineage, old_serial = envelope(git("show", f"{head}:{name}"), scope)
        if lineage != old_lineage or serial <= old_serial:
            raise ValueError(
                f"Expected the same lineage and a serial above {old_serial}."
            )
    print(f"Encrypted {label} state envelope, serial {serial}", flush=True)
    if (
        git("ls-remote", "--exit-code", "origin", "refs/heads/main").split()[0].decode()
        != head
    ):
        raise ValueError(
            "State HEAD differs from origin/main. Review before publishing."
        )
    git("add", "--", name)
    git(
        "commit", "--only", "-m", message.strip() or f"Update {label} state", "--", name
    )
    commit = git("rev-parse", "HEAD").decode().strip()
    if (
        git("rev-list", "--parents", "-1", commit).decode().split() != [commit, head]
        or git("diff", "--name-only", head, commit).splitlines() != [name.encode()]
        or git("show", f"{commit}:{name}") != data
    ):
        raise ValueError(
            "Unexpected local commit. Review the state checkout before pushing."
        )
    print(f"Local commit {commit}", flush=True)
    git("push", "--no-follow-tags", "origin", f"{commit}:refs/heads/main")
    print(f"Published {name} at {commit}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scope", type=StateScope, choices=tuple(StateScope), required=True
    )
    args = parser.parse_args()
    try:
        publish(args.scope, os.environ.get("MESSAGE", ""))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError):
        print(
            "Publication failed. Check the private checkout and origin/main before retrying.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
