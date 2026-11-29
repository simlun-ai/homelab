"""Read and record the Talos release artifacts used for node reinstalls."""

import argparse
import json
import re
import tempfile
from pathlib import Path
from typing import cast

RELEASE = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def path_for(scope: Path) -> Path:
    return scope / "talos/release.json"


def read(scope: Path, schematic: Path) -> tuple[str, str]:
    identifier = schematic.with_suffix(".id").read_text(encoding="ascii").strip()
    data = cast(
        dict[str, object], json.loads(path_for(scope).read_text(encoding="ascii"))
    )
    version = data["version"]
    images = data["installers"]
    if not isinstance(version, str) or not RELEASE.fullmatch(version):
        raise ValueError("Invalid Talos reinstall version")
    if not isinstance(images, dict):
        raise ValueError("Missing Talos reinstall installer map")
    image = cast(dict[str, object], images).get(identifier)
    if (
        not re.fullmatch(r"[0-9a-f]{64}", identifier)
        or not isinstance(image, str)
        or not re.fullmatch(
            rf"factory\.talos\.dev/metal-installer/{identifier}@sha256:[0-9a-f]{{64}}",
            image,
        )
    ):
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
    parser.add_argument("schematic", type=Path)
    args = parser.parse_args()
    print(*read(args.scope, args.schematic))


if __name__ == "__main__":
    main()
