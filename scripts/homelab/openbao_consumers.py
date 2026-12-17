"""Read explicit, cluster-scoped OpenBao grants for ESO consumers."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import cast


@dataclass(frozen=True)
class Consumer:
    cluster: str
    namespace: str
    name: str  # Both the JWT role and namespaced SecretStore use this name.
    read: tuple[str, ...]

    @property
    def mount(self) -> str:
        return f"{self.cluster}-eso"

    @property
    def service_account(self) -> str:
        return f"{self.name}-reader"

    @property
    def subject(self) -> str:
        return f"system:serviceaccount:{self.namespace}:{self.service_account}"

    @property
    def policy(self) -> str:
        return f"{self.mount}-{self.name}"

    @property
    def audience(self) -> str:
        return self.policy


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field in OpenBao consumer inventory")
    return fields


def _label(value: object, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", value
    ):
        raise ValueError(f"Invalid consumer {field}")
    return value


def kv_declaration(path: str) -> str:
    return f"secrets/openbao/workload-kv/{path}.yaml"


def _reads(cluster: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError("Expected a nonempty read list")
    paths: list[str] = []
    for grant in cast(list[object], value):
        if not isinstance(grant, dict) or grant.keys() != {"path", "declaredIn"}:
            raise ValueError("Each read grant must contain only path and declaredIn")
        entry = cast(dict[str, object], grant)
        path = entry["path"]
        if not isinstance(path, str) or not path.startswith(cluster + "/"):
            raise ValueError("Expected a path under the consuming cluster")
        if not all(
            re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", part)
            for part in path.split("/")
        ):
            raise ValueError("Expected a literal KV path")
        if path in paths:
            raise ValueError("Duplicate KV path in consumer grant")
        if entry["declaredIn"] != kv_declaration(path):
            raise ValueError(
                f"read grant for {path} requires declaredIn {kv_declaration(path)}"
            )
        paths.append(path)
    return tuple(paths)


def load_consumers(cluster_dir: Path) -> dict[str, Consumer]:
    """Derive cluster identity from the caller's cluster directory."""
    cluster = _label(cluster_dir.name, "cluster")
    source = cluster_dir / "openbao/consumers.json"
    data: object = json.loads(source.read_text(), object_pairs_hook=_unique_fields)
    if not isinstance(data, dict) or data.keys() != {"consumers"}:
        raise ValueError("Expected only the consumers field")
    entries = cast(dict[str, object], data)["consumers"]
    if not isinstance(entries, list):
        raise ValueError("Expected a list of consumers")
    result: dict[str, Consumer] = {}
    for item in cast(list[object], entries):
        if not isinstance(item, dict) or item.keys() != {"name", "namespace", "read"}:
            raise ValueError("Expected only name, namespace and read")
        entry = cast(dict[str, object], item)
        name = _label(entry["name"], "name")
        namespace = _label(entry["namespace"], "namespace")
        if name in result:
            raise ValueError(f"Duplicate consumer name {name}")
        consumer = Consumer(cluster, namespace, name, _reads(cluster, entry["read"]))
        _label(consumer.service_account, "service account")
        result[name] = consumer
    return result
