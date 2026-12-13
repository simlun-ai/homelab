"""Compatibility entry point for the Trust data encryption root."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zfs_key  # noqa: E402

_KEY = zfs_key.key_for("trust")
KEY_BYTES = zfs_key.KEY_BYTES
KEY_ID = _KEY.key_id
RECORD = _KEY.record
enroll = _KEY.enroll
recover = _KEY.recover


def main() -> int:
    return zfs_key.main("trust")


if __name__ == "__main__":
    sys.exit(main())
