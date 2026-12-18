"""Load public secret metadata offline. Never open the wrapped records."""

import argparse
import json
import re
import sys
from collections.abc import Hashable, Iterator, Sequence
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import ClassVar, cast

import yaml
from homelab_secrets import wrapping
from yaml.error import MarkedYAMLError
from yaml.events import CollectionStartEvent, ScalarEvent
from yaml.nodes import MappingNode, Node

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from homelab.secret_references import KMS_REGISTRY, validate_links

ROOT = Path(__file__).resolve().parents[2]
PATH_PART = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*")


@dataclass(frozen=True)
class WrappedRecord:
    key_id: str
    root_key: str
    file: str


@dataclass(frozen=True)
class Generate:
    method: ClassVar[str] = "generate"
    format: str
    bytes: int


@dataclass(frozen=True)
class Derive:
    method: ClassVar[str] = "derive"
    algorithm: str
    source: str
    username: str
    cost: int


@dataclass(frozen=True)
class Certificate:
    method: ClassVar[str] = "certificate"
    issuer: str
    dns_names: tuple[str, ...]
    remote_key: str

    @property
    def publisher(self) -> str:
        cluster, service, _ = self.remote_key.split("/")
        return f"cert-{cluster}-{service}"


@dataclass(frozen=True)
class Transit:
    method: ClassVar[str] = "transit"
    type: str
    required_versions: tuple[int, ...]


@dataclass(frozen=True)
class TransitCheck:
    """An independently retained test ciphertext, never the Transit key."""

    name: str
    version: int

    @property
    def record(self) -> WrappedRecord:
        return WrappedRecord(
            f"homelab/v1/trust/openbao-transit-check/{self.name}/v{self.version}/r1",
            "golden-1",
            f"wrapped/trust-openbao-transit-check-{self.name}-v{self.version}-r1.json",
        )


@dataclass(frozen=True)
class Declaration:
    description: str
    provision: Generate | Derive | Certificate | Transit
    recovery: str
    used_by: tuple[str, ...]


@dataclass(frozen=True)
class Inventory:
    wrapped: tuple[WrappedRecord, ...]
    openbao: dict[str, Declaration]  # Logical paths, in dependency order.

    def kms_checks(self) -> Iterator[TransitCheck]:
        for path, entry in self.openbao.items():
            if isinstance(entry.provision, Transit) and KMS_REGISTRY in entry.used_by:
                for version in entry.provision.required_versions:
                    yield TransitCheck(path.removeprefix("transit/"), version)


class _Loader(yaml.SafeLoader):
    def compose_node(self, parent: Node | None, index: int) -> Node | None:
        # Explicit tags can coerce values or expose malformed input in errors.
        event = cast(object, self.peek_event())  # pyright: ignore[reportUnknownMemberType] -- untyped PyYAML parser
        if isinstance(event, (ScalarEvent, CollectionStartEvent)) and event.tag:
            raise ValueError(f"remove the YAML tag at line {event.start_mark.line + 1}")
        return super().compose_node(parent, index)

    def construct_mapping(
        self, node: MappingNode, deep: bool = False
    ) -> dict[Hashable, object]:
        seen: set[str] = set()
        for key, _ in node.value:
            if key.tag != "tag:yaml.org,2002:str":
                raise ValueError(
                    f"expected a string key at line {key.start_mark.line + 1}"
                )
            if key.value in seen:
                raise ValueError(
                    f"duplicate YAML key {key.value} at line {key.start_mark.line + 1}"
                )
            seen.add(key.value)
        return super().construct_mapping(node, deep)


def _unique_json(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key}")
        result[key] = value
    return result


def _fields(value: object, label: str, *names: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a mapping")
    data = cast(dict[str, object], value)
    if missing := set(names) - data.keys():
        raise ValueError(f"{label} requires {', '.join(sorted(missing))}")
    if extra := data.keys() - set(names):
        raise ValueError(f"{label} has unexpected fields: {', '.join(sorted(extra))}")
    return data


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(
            f"{label} must be a nonempty string without surrounding whitespace"
        )
    return value


def _strings(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} must be a nonempty list")
    items = tuple(_text(s, label) for s in cast(list[object], value))
    if len(set(items)) != len(items):
        raise ValueError(f"{label} contains duplicates")
    return items


def _manifest(path: Path) -> tuple[WrappedRecord, ...]:
    data = _fields(
        json.loads(path.read_text(), object_pairs_hook=_unique_json),
        "manifest",
        "format",
        "records",
    )
    if data["format"] != "homelab-wrapped-manifest-v1":
        raise ValueError("format must be homelab-wrapped-manifest-v1")
    if not isinstance(data["records"], list):
        raise ValueError("records must be a list")
    records: list[WrappedRecord] = []
    ids: set[str] = set()
    files: set[str] = set()
    for i, raw in enumerate(cast(list[object], data["records"])):
        label = f"records[{i}]"
        item = _fields(raw, label, "key_id", "root_key", "file")
        key = _text(item["key_id"], f"{label}.key_id")
        root = _text(item["root_key"], f"{label}.root_key")
        file = _text(item["file"], f"{label}.file")
        try:
            wrapping.validate_context(key, root)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc
        if (
            not file.startswith("wrapped/")
            or not file.endswith(".json")
            or not all(PATH_PART.fullmatch(part) for part in file.split("/"))
        ):
            raise ValueError(f"{label}.file must name a JSON record under wrapped/")
        if key in ids or file in files:
            raise ValueError(f"{label} has a duplicate key_id or file")
        ids.add(key)
        files.add(file)
        records.append(WrappedRecord(key, root, file))
    return tuple(records)


def _kv_path(value: str, label: str) -> None:
    parts = value.split("/")
    if (
        len(parts) < 2
        or parts[0] in {"data", "metadata", "workload-kv", "transit"}
        or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", parts[0])
        or not all(PATH_PART.fullmatch(part) for part in parts[1:])
    ):
        raise ValueError(
            f"{label} must be a mount-relative KV path starting with the cluster"
        )


def _dns_name(name: str) -> bool:
    return len(name) <= 253 and all(
        re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", part)
        for part in name.split(".")
    )


def _kv_provision(value: object, key: str) -> Generate | Derive | Certificate:
    match value:
        case {"method": "generate"}:
            data = _fields(value, "provision", "method", "format", "bytes")
            encoding = data["format"]
            size = data["bytes"]
            if encoding not in ("base64url", "hex"):
                raise ValueError("provision.format must be base64url or hex")
            if type(size) is not int or size < 1:
                raise ValueError("provision.bytes must be a positive integer")
            return Generate(encoding, size)
        case {"method": "derive"}:
            data = _fields(
                value, "provision", "method", "algorithm", "source", "username", "cost"
            )
            if data["algorithm"] != "htpasswd-bcrypt":
                raise ValueError("provision.algorithm must be htpasswd-bcrypt")
            source = _text(data["source"], "provision.source")
            _kv_path(source, "provision.source")
            username = _text(data["username"], "provision.username")
            if username.startswith("-") or not PATH_PART.fullmatch(username):
                raise ValueError(
                    "provision.username must be a literal htpasswd username"
                )
            cost = data["cost"]
            if type(cost) is not int or not 4 <= cost <= 17:
                raise ValueError("provision.cost must be an integer from 4 to 17")
            return Derive("htpasswd-bcrypt", source, username, cost)
        case {"method": "certificate"}:
            data = _fields(value, "provision", "method", "issuer", "dnsNames")
            issuer = _text(data["issuer"], "provision.issuer")
            # The Trust certificate factory uses this fixed ClusterIssuer.
            if issuer != "letsencrypt-production":
                raise ValueError("provision.issuer must be letsencrypt-production")
            names = _strings(data["dnsNames"], "provision.dnsNames")
            if any(len(n) > 253 or not _dns_name(n.removeprefix("*.")) for n in names):
                raise ValueError("provision.dnsNames must contain DNS names")
            if len({n.lower() for n in names}) != len(names):
                raise ValueError("provision.dnsNames contains duplicate DNS names")
            return Certificate(issuer, names, key)
        case _:
            raise ValueError(
                "provision.method is missing or unsupported for workload-kv"
            )


def _transit(value: object, versions: object) -> Transit:
    data = _fields(value, "provision", "method", "type")
    if data["method"] != "transit":
        raise ValueError("provision.method must be transit")
    key_type = _text(data["type"], "provision.type")
    if key_type != "aes256-gcm96":
        raise ValueError("provision.type must be aes256-gcm96 for Talos KMS")
    if not isinstance(versions, list) or not versions:
        raise ValueError("recovery.requiredVersions must be a nonempty list")
    required: list[int] = []
    for version in cast(list[object], versions):
        if type(version) is not int or version < 1:
            raise ValueError("recovery.requiredVersions must contain positive integers")
        required.append(version)
    if len(set(required)) != len(required):
        raise ValueError("recovery.requiredVersions contains duplicates")
    return Transit(key_type, tuple(required))


def _declaration(root: Path, path: Path, logical: str) -> Declaration:
    mount, _, key = logical.partition("/")
    if mount == "workload-kv":
        _kv_path(key, "filename")
    elif mount != "transit" or not PATH_PART.fullmatch(key):
        raise ValueError(
            "expected workload-kv/<cluster>/<path>.yaml or transit/<name>.yaml"
        )
    data = _fields(
        yaml.load(path.read_text(), Loader=_Loader),
        "declaration",
        "description",
        "provision",
        "recovery",
        "usedBy",
    )
    description = _text(data["description"], "description")
    if mount == "transit":
        recovery = _fields(data["recovery"], "recovery", "method", "requiredVersions")
        provision = _transit(data["provision"], recovery["requiredVersions"])
    else:
        recovery = _fields(data["recovery"], "recovery", "method")
        provision = _kv_provision(data["provision"], key)
    expected = {
        "generate": "snapshot",
        "derive": "rederive",
        "certificate": "reissue",
        "transit": "snapshot",
    }[provision.method]
    if recovery["method"] != expected:
        raise ValueError(f"recovery.method must be {expected} for {provision.method}")
    used_by = _strings(data["usedBy"], "usedBy")
    if logical.startswith("transit/talos-") and KMS_REGISTRY not in used_by:
        raise ValueError(f"add {KMS_REGISTRY} to usedBy for this Talos KMS key")
    for file in used_by:
        if (
            not file.isprintable()
            or "\\" in file
            or any(part in {"", ".", "..", ".git"} for part in file.split("/"))
        ):
            raise ValueError("usedBy must contain repository-relative file paths")
        consumer = root / file
        if (
            consumer.is_relative_to(root / "secrets/wrapped")
            or consumer.resolve() != consumer
            or not consumer.is_file()
        ):
            raise ValueError(f"usedBy must name a public repository file: {file}")
    return Declaration(description, provision, expected, used_by)


def _files(directory: Path) -> Iterator[Path]:
    for path in sorted(directory.iterdir()):
        if path.is_symlink():
            raise ValueError(f"{path}: symlinks are not allowed")
        if path.is_dir():
            yield from _files(path)
        elif path.suffix == ".yaml" and path.is_file():
            yield path
        else:
            raise ValueError(f"{path}: expected a YAML declaration ending in .yaml")


def _ordered(entries: dict[str, Declaration]) -> dict[str, Declaration]:
    sources = {
        key: f"workload-kv/{entry.provision.source}"
        for key, entry in entries.items()
        if isinstance(entry.provision, Derive)
    }
    graph = TopologicalSorter[str]()
    for key in entries:
        graph.add(key)
    for key, source in sources.items():
        if source not in entries:
            raise ValueError(
                f"secrets/openbao/{key}.yaml: provision.source needs secrets/openbao/{source}.yaml"
            )
        graph.add(key, source)
    try:
        ordered = {name: entries[name] for name in graph.static_order()}
    except CycleError as exc:
        raise ValueError("provision.source cycle: " + " -> ".join(exc.args[1])) from exc
    for key, source in sources.items():
        field = f"secrets/openbao/{key}.yaml: provision.source"
        password = entries[source].provision
        if not isinstance(password, Generate):
            raise ValueError(f"{field} must be a generated password")
        # bcrypt uses at most 72 bytes of the encoded password.
        if password.bytes > (36 if password.format == "hex" else 54):
            raise ValueError(f"{field} exceeds bcrypt's 72-byte limit")
        if f"secrets/openbao/{key}.yaml" not in entries[source].used_by:
            raise ValueError(
                f"{field} must be listed in secrets/openbao/{source}.yaml usedBy"
            )
    return ordered


def _check_ownership(
    wrapped: tuple[WrappedRecord, ...], entries: dict[str, Declaration]
) -> None:
    for record in wrapped:
        # A new wrapping generation does not change the owner of the secret.
        identity = record.key_id.removeprefix("homelab/v1/").rsplit("/", 1)[0]
        # KV paths include the cluster. Transit key names are mount-wide.
        scoped = identity.partition("/")[2]
        candidates = [
            f"workload-kv/{identity}",
            identity,
            f"workload-kv/{record.key_id}",
        ]
        if scoped.startswith("transit/"):
            candidates.append(scoped)
        for key in candidates:
            if key in entries:
                raise ValueError(
                    f"secrets/manifest.json: {record.key_id} conflicts with "
                    f"secrets/openbao/{key}.yaml; choose one owner"
                )


def _check_publishers(entries: dict[str, Declaration]) -> None:
    source = "scripts/trust_certificates.py"
    publishers: dict[str, str] = {}
    for logical, entry in entries.items():
        path = f"secrets/openbao/{logical}.yaml"
        cert = entry.provision
        if not isinstance(cert, Certificate):
            if source in entry.used_by:
                raise ValueError(
                    f"{path}: only certificates can list {source} in usedBy"
                )
            continue
        # _kv_path already checked the cluster. The service also becomes part
        # of a Helm release name and a literal OpenBao policy path.
        if not re.fullmatch(r"[^/]+/[a-z0-9]+(?:-[a-z0-9]+)*/tls", cert.remote_key):
            raise ValueError(
                f"{path}: expected workload-kv/<cluster>/<service>/tls.yaml"
            )
        name = cert.publisher
        if len(name) > 53:
            raise ValueError(f"{path}: publisher {name} exceeds 53 characters")
        if name in publishers:
            raise ValueError(f"{path} and {publishers[name]} both use publisher {name}")
        publishers[name] = path
        if source not in entry.used_by:
            raise ValueError(f"{path}: add {source} to usedBy")


def load_inventory(root: Path = ROOT) -> Inventory:
    root = root.resolve()
    public = root / "secrets"
    manifest = public / "manifest.json"
    declarations = public / "openbao"
    if public.is_symlink() or manifest.is_symlink() or declarations.is_symlink():
        raise ValueError(
            "secrets: expected public files and directories without symlinks"
        )
    try:
        wrapped = _manifest(manifest)
    except ValueError as exc:
        raise ValueError(f"secrets/manifest.json: {exc}") from exc
    entries: dict[str, Declaration] = {}
    for path in _files(declarations):
        logical = path.relative_to(declarations).with_suffix("").as_posix()
        try:
            entries[logical] = _declaration(root, path, logical)
        except (yaml.YAMLError, RecursionError) as exc:
            message = f"{path.relative_to(root)}: invalid YAML"
            if isinstance(exc, MarkedYAMLError) and exc.problem_mark:
                message += f" near line {exc.problem_mark.line + 1}"
            raise ValueError(message) from None
        except ValueError as exc:
            raise ValueError(f"{path.relative_to(root)}: {exc}") from exc
    if not entries:
        raise ValueError("secrets/openbao: no declarations found")
    _check_ownership(wrapped, entries)
    ordered = _ordered(entries)
    _check_publishers(ordered)
    validate_links(
        root,
        {
            f"secrets/openbao/{key}.yaml": entry.used_by
            for key, entry in ordered.items()
        },
    )
    inventory = Inventory(wrapped, ordered)
    for check in inventory.kms_checks():
        if check.record not in wrapped:
            raise ValueError(
                f"secrets/openbao/transit/{check.name}.yaml: reserve {check.record.file} "
                f"as {check.record.key_id} ({check.record.root_key}) in secrets/manifest.json"
            )
    return inventory


def print_inventory(inventory: Inventory, *, verbose: bool) -> None:
    identifiers = [record.key_id for record in inventory.wrapped]
    width = max(map(len, ["ID OR PATH", *identifiers, *inventory.openbao]))

    def row(store: str, key: str, provision: str, recovery: str) -> None:
        print(f"{store:<7}  {key:<{width}}  {provision:<11}  {recovery}")

    row("STORE", "ID OR PATH", "PROVISION", "RECOVERY")
    for record in inventory.wrapped:
        row("wrapped", record.key_id, "wrap", f"unwrap ({record.root_key})")
    for path, entry in inventory.openbao.items():
        row("openbao", path, entry.provision.method, entry.recovery)
        if verbose:
            description = entry.description
            print(
                "  " + (description if description.isprintable() else repr(description))
            )
            print("  usedBy")
            for consumer in entry.used_by:
                print(f"    {consumer}")


def main(root: Path = ROOT, argv: Sequence[str] = ()) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("validate", "list"), nargs="?", default="validate"
    )
    parser.add_argument(
        "--verbose", action="store_true", help="include descriptions and consumer files"
    )
    args = parser.parse_args(argv)
    try:
        inventory = load_inventory(root)
    except (ValueError, OSError) as exc:
        print(f"FAIL  {exc}", file=sys.stderr)
        return 1
    if args.action == "list":
        print_inventory(inventory, verbose=args.verbose)
    else:
        print(
            f"PASS  {len(inventory.wrapped)} wrapped records, {len(inventory.openbao)} OpenBao declarations"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(argv=sys.argv[1:]))
