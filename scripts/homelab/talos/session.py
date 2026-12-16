"""Read an explicitly selected admin session without acquiring new credentials."""

import json
import os
import stat
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from . import authority, bootstrap, credentials

MARKER = "HOMELAB_ADMIN_SESSION"
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


@dataclass(frozen=True)
class Session:
    talosconfig: bytes = field(repr=False)
    kubeconfig: bytes = field(repr=False)
    expires_at: datetime


def _read(directory: int, name: str) -> bytes:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as source:
        info = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_nlink != 1
            or not 0 < info.st_size <= credentials.MAX_FILE
        ):
            raise ValueError("Invalid session file")
        credentials.require_tmpfs(source.fileno())
        data = source.read(credentials.MAX_FILE + 1)
        if len(data) != info.st_size:
            raise ValueError("Session file changed while reading")
        return data


def _files(root: Path, path: Path, cluster: str) -> tuple[bytes, bytes]:
    if (
        not path.is_absolute()
        or path.parent != root.resolve(strict=True)
        or path.name in ("", "..")
    ):
        raise ValueError("Unexpected workspace location")
    base = os.open(root, DIRECTORY)
    try:
        credentials.require_ram_root(base)
        directory = os.open(path.name, DIRECTORY, dir_fd=base)
        try:
            credentials.require_private_directory(directory)
            if json.loads(_read(directory, "session.json")) != {"cluster": cluster}:
                raise ValueError("Unexpected session metadata")
            return _read(directory, "talosconfig"), _read(directory, "kubeconfig")
        finally:
            os.close(directory)
    finally:
        os.close(base)


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Expected configuration mapping")
    return cast(dict[str, object], value)


def _entry(value: object, name: str, key: str) -> dict[str, object]:
    entries = cast(list[object], value) if isinstance(value, list) else []
    if len(entries) != 1:
        raise ValueError("Expected one kubeconfig entry")
    row = _mapping(entries[0])
    if row["name"] != name:
        raise ValueError("Wrong kubeconfig entry")
    return _mapping(row[key])


def _expiry(
    ca: object, cert: object, key: object, role: str, now: datetime, skew: int = 0
) -> datetime:
    client = credentials.verify_client_material(
        authority.decode(ca), authority.decode(cert), authority.decode(key), role, now
    )
    start, end = client.not_valid_before_utc, client.not_valid_after_utc
    if start > now or end - start > timedelta(
        hours=credentials.CLIENT_HOURS, seconds=skew
    ):
        raise ValueError("Invalid certificate lifetime")
    return end


def validate(
    talosconfig: bytes, kubeconfig: bytes, cluster: str, node: str, endpoint: str
) -> Session:
    """Check both native clients and use the earlier of their actual expiries."""
    now = datetime.now(UTC)
    talos = _mapping(authority.load(talosconfig))
    contexts = _mapping(talos["contexts"])
    if talos["context"] != cluster or set(contexts) != {cluster}:
        raise ValueError("Unexpected Talos context")
    context = _mapping(contexts[cluster])
    if (
        context["endpoints"] != [node]
        or context["nodes"] != [node]
        or set(context) != {"endpoints", "nodes", "ca", "crt", "key"}
    ):
        raise ValueError("Unexpected Talos target")
    talos_end = _expiry(context["ca"], context["crt"], context["key"], "os:admin", now)

    kube = _mapping(authority.load(kubeconfig))
    admin = f"admin@{cluster}"
    target = _entry(kube["clusters"], cluster, "cluster")
    binding = _entry(kube["contexts"], admin, "context")
    user = _entry(kube["users"], admin, "user")
    # Only accept inline certificate authentication from the native generator.
    if (
        kube["apiVersion"] != "v1"
        or kube["kind"] != "Config"
        or kube["current-context"] != admin
        or binding["cluster"] != cluster
        or binding["user"] != admin
        or target["server"] != endpoint
        or set(target) != {"server", "certificate-authority-data"}
        or set(user) != {"client-certificate-data", "client-key-data"}
    ):
        raise ValueError("Unexpected Kubernetes target or authentication")
    # Ten seconds of Talos backdating plus one second of timestamp rounding.
    kube_end = _expiry(
        target["certificate-authority-data"],
        user["client-certificate-data"],
        user["client-key-data"],
        "system:masters",
        now,
        skew=11,
    )
    expires_at = min(talos_end, kube_end)
    if expires_at <= now:
        raise bootstrap.PreflightError("Admin session expired. Start a new session.")
    return Session(talosconfig, kubeconfig, expires_at)


def resolve(cluster: str, ram_root: Path, node: str, endpoint: str) -> Session | None:
    marker = os.environ.get(MARKER)
    if marker is None:
        return None
    try:
        talos, kube = _files(ram_root, Path(marker), cluster)
        return validate(talos, kube, cluster, node, endpoint)
    except bootstrap.PreflightError:
        raise
    except Exception:
        # Parsing errors can contain credential bytes. Never fall back to a touch.
        raise bootstrap.PreflightError(
            f"Invalid admin session for {cluster}. Exit and start a new session."
        ) from None
