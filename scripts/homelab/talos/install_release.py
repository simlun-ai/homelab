"""Read and record the Talos release artifacts used for node reinstalls."""

import argparse
import json
import re
import tempfile
from pathlib import Path
from typing import cast

RELEASE = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
INSTALLER = re.compile(
    r"factory\.talos\.dev/metal-installer/([0-9a-f]{64})@sha256:[0-9a-f]{64}"
)


def path_for(scope: Path) -> Path:
    return scope / "talos/release.json"


def installer_schematic(image: str) -> str:
    match = INSTALLER.fullmatch(image)
    if match is None:
        raise ValueError("Invalid digest-pinned reinstall installer")
    return match[1]


def read(scope: Path, schematic: Path | None = None) -> tuple[str, str]:
    data = cast(
        dict[str, object], json.loads(path_for(scope).read_text(encoding="ascii"))
    )
    version = data["version"]
    images = data["installers"]
    if not isinstance(version, str) or not RELEASE.fullmatch(version):
        raise ValueError("Invalid Talos reinstall version")
    if not isinstance(images, dict):
        raise ValueError("Missing Talos reinstall installer map")
    installers = cast(dict[str, object], images)
    if schematic is None:
        if len(installers) != 1:
            raise ValueError(
                "Expected one reinstall installer or an explicit schematic"
            )
        identifier, image = next(iter(installers.items()))
    else:
        identifier = schematic.with_suffix(".id").read_text(encoding="ascii").strip()
        image = installers.get(identifier)
    if not isinstance(image, str) or installer_schematic(image) != identifier:
        raise ValueError("No digest-pinned reinstall installer for the node schematic")
    return version, image


def write(scope: Path, version: str, images: dict[str, str]) -> Path:
    target = path_for(scope)
    content = (
        json.dumps({"version": version, "installers": images}, indent=2, sort_keys=True)
        + "\n"
    )
    if target.is_file() and target.read_text() == content:
        return target
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="ascii", dir=target.parent, delete=False
    )
    pending = Path(handle.name)
    try:
        with handle:
            handle.write(content)
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", type=Path)
    parser.add_argument("schematic", type=Path, nargs="?")
    args = parser.parse_args()
    print(*read(args.scope, args.schematic))


if __name__ == "__main__":
    main()
