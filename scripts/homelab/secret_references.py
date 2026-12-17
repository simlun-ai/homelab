"""Check public OpenBao declarations and their consumers in both directions."""

import json
import re
from collections.abc import Iterator
from pathlib import Path

from homelab.openbao_consumers import kv_declaration, load_consumers

# These are reserved, standalone lines in source files, including Helm YAML.
DECLARATION_PATH = r"secrets/openbao/[a-zA-Z0-9_./-]+\.yaml"
DECLARATION_COMMENT = re.compile(
    rf"^[ \t]*# OpenBao declaration: ({DECLARATION_PATH})[ \t]*\r?$(?:\n)?",
    re.MULTILINE,
)

# Keep the source roots and extensions in sync with .dockerignore.
SOURCE_ROOTS = ("clusters", "scripts", "support", "secrets/openbao")
SUFFIXES = {".json", ".py", ".sh", ".tf", ".tpl", ".yaml", ".yml"}
SKIP = {"__pycache__", "bin", "boot", "build", "dist", "rendered"}


def _scan_error(error: OSError) -> None:
    # Path.walk silently skips unreadable directories by default.
    raise error


def _sources(root: Path) -> Iterator[Path]:
    # Discover consumers independently of usedBy, also in a Git-free build.
    for folder in SOURCE_ROOTS:
        base = root / folder
        if base.is_symlink() or (base.exists() and not base.is_dir()):
            raise ValueError(f"{folder}: expected a public source directory")
        if not base.exists():
            continue
        for directory, dirs, files in base.walk(on_error=_scan_error):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP)
            for name in sorted(files):
                path = directory / name
                if path.suffix not in SUFFIXES or ".generated." in name:
                    continue
                if path.is_symlink() or not path.is_file():
                    raise ValueError(
                        f"{path.relative_to(root)}: expected a regular file"
                    )
                yield path


def _json_links(text: str) -> set[str]:
    links: set[str] = set()

    def collect(pairs: list[tuple[str, object]]) -> None:
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate JSON field")
        if "declaredIn" not in fields:
            return
        target = fields["declaredIn"]
        if not isinstance(target, str) or not re.fullmatch(DECLARATION_PATH, target):
            raise ValueError("expected a declaredIn path under secrets/openbao/")
        links.add(target)

    json.loads(text, object_pairs_hook=collect)
    return links


def _links(path: Path) -> set[str]:
    if path.match("clusters/*/openbao/consumers.json"):
        # The strict reader verifies each declaredIn against the actual ACL path.
        readers = load_consumers(path.parents[1])
        return {
            kv_declaration(key) for reader in readers.values() for key in reader.read
        }
    text = path.read_text()
    if path.suffix == ".json":
        return _json_links(text)
    links: set[str] = set()
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("# OpenBao declaration:"):
            match = DECLARATION_COMMENT.fullmatch(line)
            if not match:
                raise ValueError(
                    f"invalid OpenBao declaration comment at line {number}"
                )
            links.add(match[1])
    return links


def validate_links(root: Path, expected: dict[str, tuple[str, ...]]) -> None:
    missing = {(target, file) for target, files in expected.items() for file in files}
    for path in _sources(root):
        consumer = path.relative_to(root).as_posix()
        try:
            links = _links(path)
        except ValueError as exc:
            raise ValueError(f"{consumer}: {exc}") from exc
        for target in sorted(links):
            if target not in expected:
                raise ValueError(f"{consumer}: no such OpenBao declaration: {target}")
            if consumer not in expected[target]:
                raise ValueError(
                    f"{target}: add {consumer} to usedBy or remove its reference"
                )
            missing.remove((target, consumer))
    if missing:
        target, consumer = min(missing)
        marker = (
            "declaredIn"
            if consumer.endswith(".json")
            else "OpenBao declaration comment"
        )
        raise ValueError(f"{consumer}: missing {marker} for {target} listed in usedBy")
