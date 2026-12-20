"""Check the installed workstation environment against its local pip pins."""

import os
import re
import sys
import sysconfig
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def check_pins(requirements: Path) -> None:
    for line in requirements.read_text().replace("\\\n", " ").splitlines():
        spec = line.partition("#")[0].strip()
        if not spec:
            continue
        pin, *hashes = spec.split()
        package, separator, expected = pin.partition("==")
        if not separator or not package or not expected:
            sys.exit(f"Expected an exact package pin in {requirements.name}: {pin}")
        if not hashes or not all(
            re.fullmatch(r"--hash=sha256:[0-9a-f]{64}", item) for item in hashes
        ):
            sys.exit(f"Expected SHA-256 wheel hashes in {requirements.name}: {pin}")
        try:
            actual = version(package)
        except PackageNotFoundError:
            actual = "missing"
        if actual != expected:
            sys.exit(f"Expected {pin}, found {actual}. Run make python-tools.")


def main(project: Path) -> None:
    major, minor = sys.version_info[:2]
    target = f"{sys.implementation.name}-{major}.{minor}-{sysconfig.get_platform()}"
    bundle = project / "offline" / target
    if not (bundle / "requirements.lock").is_file():
        sys.exit(
            f"Missing HSM bundle for {target}. Check tools/homelab-hsm and run make python-tools."
        )
    check_pins(bundle / "requirements.lock")
    check_pins(Path(__file__).resolve().parents[1] / "requirements.txt")
    for cli in ("homelab-wrap", "homelab-unwrap", "homelab-hsm"):
        if not os.access(Path(sys.executable).with_name(cli), os.X_OK):
            sys.exit(f"Missing {cli}. Run make python-tools.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
