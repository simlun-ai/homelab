"""Read the per-cluster Python maintenance image pin."""

import re
from pathlib import Path

import yaml

from .authority import field


def python_image(scope: Path) -> str:
    pins = scope / "versions.yaml"
    message = f"Set a digest-pinned maintenance_python.image in {pins}"
    try:
        versions: object = yaml.safe_load(pins.read_text(encoding="utf-8"))
        image = field(field(versions, "maintenance_python"), "image")
    except (OSError, KeyError, ValueError, yaml.YAMLError) as exc:
        raise ValueError(message) from exc
    if not isinstance(image, str) or not re.fullmatch(
        r"[^\s@,]+@sha256:[0-9a-f]{64}", image
    ):
        raise ValueError(message)
    return image
