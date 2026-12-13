"""Render the committed public Talos patch bundle for Trust."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import talos_render

ROOT = Path(__file__).resolve().parent
PATCHES = ROOT / "talos" / "patches"
RENDERED = ROOT / "talos" / "rendered" / "trust-cp1.yaml"
LAYERS = ("cluster", "controlplane", "nodes/trust-cp1")


def render() -> bytes:
    return talos_render.render_documents(PATCHES, LAYERS)


if __name__ == "__main__":
    sys.exit(talos_render.main(ROOT, RENDERED, render))
