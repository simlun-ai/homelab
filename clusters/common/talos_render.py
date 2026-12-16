"""Deterministically assemble public native Talos configuration documents."""

import argparse
import re
import sys
from collections.abc import Callable
from pathlib import Path

META = re.compile(r"^(version|apiVersion|kind|name):[ \t]*(.+?)[ \t]*$", re.M)
SENSITIVE = re.compile(
    r"^[ \t]*(?:token|secret|secrets|key|privateKey|crt|cert|certificate|"
    r"clientSecret|bootstrapToken|password|ca)[ \t]*:",
    re.M | re.I,
)


def render_documents(patches: Path, layers: tuple[str, ...]) -> bytes:
    documents: list[str] = []
    identities: set[tuple[str, str, str]] = set()
    for layer in layers:
        directory = patches / layer
        if not directory.is_dir():
            if layer == "controlplane":
                continue  # Role-specific patches are optional.
            raise ValueError(f"Missing patch directory: {directory}")
        for path in sorted(directory.glob("*.yaml")):
            source = path.read_bytes().decode("utf-8")
            if not source.strip() or "\r" in source or not source.endswith("\n"):
                raise ValueError(f"Expected nonempty LF-terminated patch: {path}")
            if re.search(r"(?m)^---(?:[ \t]|$)|^\.\.\.(?:[ \t]|$)", source):
                raise ValueError(f"Use one YAML document per patch file: {path}")
            if SENSITIVE.search(source):
                raise ValueError(f"Potential sensitive field in patch: {path}")
            pairs = META.findall(source)
            metadata = dict(pairs)
            if len(pairs) != len(metadata):
                raise ValueError(f"Duplicate Talos document metadata: {path}")
            if "version" in metadata:
                # The cluster portion of the base machine config has no kind.
                if metadata != {"version": "v1alpha1"} or not re.search(
                    r"^cluster:$", source, re.M
                ):
                    raise ValueError(f"Expected a v1alpha1 cluster patch: {path}")
                identity = ("v1alpha1", "machine/cluster", "")
            else:
                if metadata.get("apiVersion") != "v1alpha1" or not metadata.get("kind"):
                    raise ValueError(f"Expected one native v1alpha1 document: {path}")
                identity = (
                    metadata["apiVersion"],
                    metadata["kind"],
                    metadata.get("name", ""),
                )
            if identity in identities:
                raise ValueError(f"Duplicate Talos document {identity}: {path}")
            identities.add(identity)
            documents.append(source.rstrip("\n"))
    if not documents:
        raise ValueError("No Talos patch documents found")
    return ("\n---\n".join(documents) + "\n").encode("utf-8")


def main(root: Path, rendered: Path, render: Callable[[], bytes]) -> int:
    cluster = root.name.capitalize()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("render", "check"))
    action = parser.parse_args().action
    try:
        expected = render()
        if action == "check":
            if not rendered.is_file() or rendered.read_bytes() != expected:
                print(
                    f"Rendered {cluster} YAML is stale; run make -C clusters/{root.name} render",
                    file=sys.stderr,
                )
                return 1
            print(f"{cluster} rendered YAML matches the patches.")
        else:
            rendered.parent.mkdir(parents=True, exist_ok=True)
            rendered.write_bytes(expected)
            print(f"Rendered {rendered.relative_to(root)}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"{cluster} rendering failed: {exc}", file=sys.stderr)
        return 1
