"""Compatibility entry point for installing the Trust data encryption key."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zfs_key_install  # noqa: E402


def main() -> int:
    return zfs_key_install.main("trust")


if __name__ == "__main__":
    sys.exit(main())
