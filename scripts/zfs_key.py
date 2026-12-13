"""Enroll or verify a wrapped key for a manual ZFS encryption root."""

import argparse
import hmac
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from homelab.talos import bootstrap as secrets  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KEY_BYTES = 32
SCOPES = ("trust", "backup")


@dataclass(frozen=True)
class ZFSKeyRecord:
    record: Path
    key_id: str

    def recover(self, unwrap: str) -> bytes:
        with secrets.hsm_progress_terminal() as terminal:
            key = secrets.recover_bundle(
                unwrap, record=self.record, key_id=self.key_id, stderr=terminal
            )
        if len(key) != KEY_BYTES:
            raise ValueError("Wrapped ZFS key must recover exactly 32 bytes")
        return key

    def enroll(self, wrap: str, unwrap: str) -> None:
        if os.path.lexists(self.record):
            raise FileExistsError("ZFS key record already exists")
        key = os.urandom(KEY_BYTES)
        print("Touch the YubiKey to wrap and verify the new ZFS key.", flush=True)
        with secrets.hsm_progress_terminal() as terminal:
            secrets.wrap_bundle(
                key, wrap, record=self.record, key_id=self.key_id, stderr=terminal
            )
        print("Touch the YubiKey again for independent recovery.", flush=True)
        if not hmac.compare_digest(key, self.recover(unwrap)):
            raise ValueError("Independently recovered ZFS key did not match")
        print("PASS: ZFS key wrapped and independently recovered.")


def key_for(scope: str) -> ZFSKeyRecord:
    if scope not in SCOPES:
        raise ValueError("Unknown ZFS key scope")
    pool = f"{scope}-data"
    return ZFSKeyRecord(
        ROOT / "secrets/wrapped" / f"{pool}-zfs-r1.json",
        f"homelab/v1/{scope}/zfs/{scope}-cp1/{pool}/root/r1",
    )


def main(scope: str | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enroll", "verify"))
    if scope is None:
        parser.add_argument("--scope", choices=SCOPES, required=True)
    parser.add_argument("--wrap", type=Path)
    parser.add_argument("--unwrap", type=Path, required=True)
    args = parser.parse_args()
    if (args.action == "enroll") != (args.wrap is not None):
        parser.error("--wrap is required only for enrollment")
    try:
        secrets.harden()
        key = key_for(args.scope if scope is None else scope)
        secrets.require_private_repository(root=ROOT, record=key.record)
        unwrap = secrets.executable(args.unwrap, "homelab-unwrap")
        if args.wrap is not None:
            key.enroll(secrets.executable(args.wrap, "homelab-wrap"), unwrap)
        else:
            if not key.record.is_file() or key.record.is_symlink():
                raise FileNotFoundError("ZFS key record missing")
            print("Touch the YubiKey to verify ZFS key recovery.", flush=True)
            key.recover(unwrap)
            print("PASS: wrapped ZFS key recovered as 32 bytes.")
    except FileExistsError:
        print("ZFS record already exists. Use zfs-key-verify.", file=sys.stderr)
        return 1
    except secrets.PreflightError as exc:
        print(f"ZFS key preflight failed: {exc}", file=sys.stderr)
        return 1
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ):
        print(
            "ZFS key operation failed. If a record was written, inspect its status "
            "and verify it before retrying enrollment.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
