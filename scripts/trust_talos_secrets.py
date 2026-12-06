"""Generate-once and pipe-only recovery for the Trust Talos secrets bundle.

No secret-bearing machine configuration or apply functionality is provided here.
"""

import argparse
import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from homelab.talos import bootstrap

MAX_SECRETS = bootstrap.MAX_SECRETS
ROOT_KEY = bootstrap.ROOT_KEY
PreflightError = bootstrap.PreflightError
capture_bundle = bootstrap.capture_bundle
executable = bootstrap.executable
harden = bootstrap.harden
hsm_progress_terminal = bootstrap.hsm_progress_terminal
recover_bundle = bootstrap.recover_bundle
wrap_bundle = bootstrap.wrap_bundle

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "secrets/wrapped/trust-talos-bootstrap.json"
KEY_ID = "homelab/v1/trust/talos/bootstrap/r1"


def cluster_version(component: str) -> str:
    return bootstrap.cluster_version(component, ROOT / "clusters/trust")


def talos_version() -> str:
    return cluster_version("talos")


def require_private_repository(
    *, root: Path | None = None, record: Path | None = None
) -> None:
    bootstrap.require_private_repository(
        root=ROOT if root is None else root,
        record=RECORD if record is None else record,
    )


def generate(talosctl: str) -> bytes:
    return bootstrap.generate_secrets(talosctl, talos_version())


def initialize(talosctl: str, wrap_cli: str) -> None:
    if os.path.lexists(RECORD):
        raise FileExistsError("Talos bootstrap record already exists")
    plaintext = generate(talosctl)
    with hsm_progress_terminal() as terminal:
        wrap_bundle(plaintext, wrap_cli, record=RECORD, key_id=KEY_ID, stderr=terminal)
    print("Verified encrypted Trust bootstrap record created.", file=sys.stderr)


def require_pipe() -> None:
    mode = os.fstat(sys.stdout.fileno()).st_mode
    if not (stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
        raise ValueError("Plaintext recovery requires a pipe or socket")


def recover(unwrap_cli: str) -> None:
    require_pipe()
    with hsm_progress_terminal() as terminal:
        plaintext = recover_bundle(
            unwrap_cli, record=RECORD, key_id=KEY_ID, stderr=terminal
        )
    sys.stdout.buffer.write(plaintext)
    sys.stdout.buffer.flush()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "recover"))
    parser.add_argument("--talosctl", type=Path)
    parser.add_argument("--wrap", type=Path)
    parser.add_argument("--unwrap", type=Path)
    args = parser.parse_args()
    stage = "workstation safety checks"
    try:
        harden()
        stage = "private repository checks"
        require_private_repository()
        stage = "executable selection"
        if args.action == "init":
            if args.talosctl is None or args.wrap is None or args.unwrap is not None:
                raise ValueError("init requires --talosctl and --wrap only")
            talosctl = executable(args.talosctl, "talosctl")
            wrap_cli = executable(args.wrap, "homelab-wrap")
            stage = "initialization"
            initialize(talosctl, wrap_cli)
        else:
            if (
                args.unwrap is None
                or args.talosctl is not None
                or args.wrap is not None
            ):
                raise ValueError("recover requires --unwrap only")
            unwrap_cli = executable(args.unwrap, "homelab-unwrap")
            stage = "recovery"
            recover(unwrap_cli)
    except PreflightError as exc:
        print(f"Talos bootstrap preflight failed: {exc}", file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        # Never expose subprocess stderr: it may contain secret-bearing content.
        print(
            f"Talos bootstrap operation failed during {stage}; details suppressed. "
            "Check the private record, swap, output pipe, token and touch.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
