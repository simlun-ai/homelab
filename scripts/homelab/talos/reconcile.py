"""Check and reconcile the full Talos configuration of an installed node."""

import re
from typing import cast

import yaml

from . import authority, bootstrap, config


def _spec(command: list[str], fd: int, *resource: str) -> object:
    report = bootstrap.capture_bundle(
        [*command, "get", *resource, "-o", "yaml"],
        timeout=20,
        pass_fds=(fd,),
    )
    return authority.field(yaml.safe_load(report), "spec")


def verify_node(command: list[str], fd: int, cluster: str, uuid: str) -> None:
    observed = authority.field(_spec(command, fd, "systeminformation"), "uuid")
    if not isinstance(observed, str) or observed.lower() != uuid:
        raise bootstrap.PreflightError(
            f"Responding node does not match the verified {cluster} UUID"
        )


def config_documents(
    content: str | bytes,
) -> dict[tuple[str, str, str], dict[str, object]]:
    result: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in yaml.safe_load_all(content):
        if not isinstance(row, dict):
            raise ValueError("Expected a Talos configuration document")
        document = cast(dict[str, object], row)
        identity = (
            str(document.get("apiVersion", document.get("version", ""))),
            str(document.get("kind", "machine/cluster")),
            str(document.get("name", "")),
        )
        if identity in result:
            raise ValueError("Duplicate Talos configuration document")
        result[identity] = document
    if not result:
        raise ValueError("Empty Talos machine configuration")
    return result


def _only_admin_lifetime_changed(before: object, after: object) -> bool:
    """Never describe other cluster drift as just a certificate lifetime change."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    old = cast(dict[str, object], before).copy()
    new = cast(dict[str, object], after).copy()
    old_admin = old.pop("adminKubeconfig", {})
    new_admin = new.pop("adminKubeconfig", {})
    return (
        old == new
        and isinstance(old_admin, dict)
        and isinstance(new_admin, dict)
        and set(cast(dict[str, object], old_admin)) <= {"certLifetime"}
        and set(cast(dict[str, object], new_admin)) == {"certLifetime"}
    )


def config_changes(current: str, desired: bytes) -> list[str]:
    live, target = config_documents(current), config_documents(desired)
    changes: list[str] = []
    for identity, document in target.items():
        _, kind, name = identity
        label = f"{kind} {name}".rstrip()
        if identity not in live:
            changes.append(f"Add {label}")
            continue
        existing = live[identity]
        for field in sorted(existing.keys() | document.keys()):
            if (
                field in existing
                and field in document
                and existing[field] == document[field]
            ):
                continue
            if (
                kind == "machine/cluster"
                and field == "cluster"
                and _only_admin_lifetime_changed(
                    existing.get(field), document.get(field)
                )
            ):
                changes.append("Update cluster.adminKubeconfig.certLifetime")
                continue
            if kind == "KubeNodeConfig" and field == "taints":
                before, after = existing.get(field, {}), document.get(field, {})
                if isinstance(before, dict) and isinstance(after, dict):
                    before_taints = cast(dict[str, object], before)
                    control_plane = "node-role.kubernetes.io/control-plane"
                    if (
                        before_taints.get(control_plane) == "NoSchedule"
                        and {
                            key: value
                            for key, value in before_taints.items()
                            if key != control_plane
                        }
                        == after
                    ):
                        changes.append(
                            f"Remove {control_plane}: NoSchedule from {label}"
                        )
                        continue
            changes.append(
                f"Update {label}.{field}"
                if field in document
                else f"Remove an undeclared field from {label}"
            )
    removed = len(live.keys() - target.keys())
    if removed:
        changes.append(f"Remove {removed} undeclared configuration document(s)")
    return changes


def run(
    command: list[str],
    fd: int,
    machine: bytes,
    *,
    cluster: str,
    uuid: str,
    preview: bool,
) -> None:
    verify_node(command, fd, cluster, uuid)
    disk = authority.field(_spec(command, fd, "SystemDisks.block.talos.dev"), "diskID")
    if not isinstance(disk, str) or not re.fullmatch(r"md\d+", disk):
        raise bootstrap.PreflightError(
            f"{cluster} must be running from its installed OS mirror"
        )
    config.validate_machine(command[0], machine)

    def live_config() -> str:
        body = _spec(command, fd, "machineconfig", "v1alpha1")
        if not isinstance(body, str):
            raise bootstrap.PreflightError(
                "Talos did not return the full live machine config"
            )
        return body

    changes = config_changes(live_config(), machine)
    if not changes:
        print(f"PASS: {cluster}'s machine configuration matches the repository.")
        return
    config.reconcile_machine(command, fd, machine, preview=True)
    print(f"{cluster} Talos configuration changes (field values omitted):", flush=True)
    for change in changes:
        print(f"  {change}", flush=True)
    if not preview:
        config.reconcile_machine(command, fd, machine, preview=False)
        if config_changes(live_config(), machine):
            raise bootstrap.PreflightError(
                f"{cluster}'s live configuration still differs after apply"
            )
        print(
            f"PASS: {cluster}'s live configuration matches the repository after apply."
        )
