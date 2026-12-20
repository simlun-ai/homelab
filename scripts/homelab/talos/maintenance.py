"""Run authenticated Talos maintenance with a pinned Python image."""

import base64
import os
import re
import subprocess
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


def debug_python(
    command: list[str],
    fd: int,
    image: str,
    source: Path,
    *arguments: str,
    namespace: str = "inmem",
) -> bytes:
    encoded = base64.b64encode(source.read_bytes()).decode("ascii")
    program = f"exec(__import__('base64').b64decode('{encoded}'))"
    args = ("/usr/local/bin/python3", "-I", "-B", "-c", program, *arguments)
    if any("," in arg for arg in args):
        raise ValueError("Talos debug arguments must not contain commas")
    # Talos cancels its debug stream on stdin EOF. Keep the write end open
    # while subprocess.run drains the container's output.
    read_end, write_end = os.pipe()
    try:
        return subprocess.check_output(
            [
                *command,
                "debug",
                "--namespace",
                namespace,
                image,
                "--args",
                ",".join(args),
            ],
            stdin=read_end,
            pass_fds=(fd,),
            timeout=180,
        )
    finally:
        os.close(read_end)
        os.close(write_end)
