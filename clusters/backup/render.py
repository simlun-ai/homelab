"""Render the committed public Talos patch bundle for Backup."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import talos_render

ROOT = Path(__file__).resolve().parent
PATCHES = ROOT / "talos" / "patches"
RENDERED = ROOT / "talos" / "rendered" / "backup-cp1.yaml"
LAYERS = ("cluster", "controlplane", "nodes/backup-cp1")


def render() -> bytes:
    return talos_render.render_documents(PATCHES, LAYERS)


if __name__ == "__main__":
    sys.exit(talos_render.main(ROOT, RENDERED, render))
