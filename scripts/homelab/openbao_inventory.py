"""OpenBao inventory permissions, Transit checks and KV v2 operations."""

import json
import re
import secrets
import shutil
import subprocess
from typing import cast

from homelab import openbao
from homelab.secret_inventory import Declaration, Derive, Generate, Inventory, Transit


def metadata_path(key: str) -> str:
    return f"workload-kv/metadata/{key}"


def data_path(key: str) -> str:
    return f"workload-kv/data/{key}"


def transit_path(name: str) -> str:
    return f"transit/keys/{name}"


def policies(inventory: Inventory) -> tuple[str, str]:
    """Render the check and seed policies from validated public declarations."""
    sources = {
        entry.provision.source
        for entry in inventory.openbao.values()
        if isinstance(entry.provision, Derive)
    }
    check: list[str] = []
    seed: list[str] = []
    for logical, entry in sorted(inventory.openbao.items()):
        _, _, key = logical.partition("/")
        if isinstance(entry.provision, Transit):
            check.append(f'path "{transit_path(key)}" {{ capabilities = ["read"] }}\n')
            continue
        metadata = f'path "{metadata_path(key)}" {{ capabilities = ["read"] }}\n'
        check.append(metadata)
        if isinstance(entry.provision, (Generate, Derive)):
            seed.append(metadata)
            capabilities = ["create", "read"] if key in sources else ["create"]
            seed.append(
                f'path "{data_path(key)}" {{ capabilities = {json.dumps(capabilities)} }}\n'
            )
    # OpenBao rejects an empty document. A comment replaces any old grants.
    return "".join(check), "".join(seed) or "# No generated or derived entries\n"


def _metadata(client: openbao.Client, path: str) -> dict[str, object] | None:
    try:
        result = client.request("GET", path)
    except openbao.APIError as error:
        if error.status == 404:
            return None
        raise
    if isinstance(result, dict):
        data = cast(dict[str, object], result).get("data")
        if isinstance(data, dict):
            return cast(dict[str, object], data)
    raise ValueError("Invalid OpenBao metadata")


def state(client: openbao.Client, key: str) -> str:
    """Inspect a mount-relative KV path without reading its value."""
    metadata = _metadata(client, metadata_path(key))
    if metadata is None:
        return "missing"
    version = metadata.get("current_version")
    versions = metadata.get("versions")
    if type(version) is int:
        if version == 0 and versions in (None, {}):
            return "missing"
        if version > 0 and isinstance(versions, dict):
            # JSON object keys are strings, including the KV version number.
            current = cast(dict[str, object], versions).get(str(version))
            match current:
                case {"destroyed": False, "deletion_time": ""}:
                    return "present"
                case {"destroyed": bool(), "deletion_time": str()}:
                    return "recover"
                case _:
                    pass
    raise ValueError("Invalid OpenBao KV metadata")


def transit_state(client: openbao.Client, name: str, expected: Transit) -> str:
    """Inspect an existing Transit key without using or provisioning it."""
    info = _metadata(client, transit_path(name))
    if info is None:
        return "missing"
    latest = info.get("latest_version")
    versions = info.get("keys")
    available = info.get("min_available_version")
    decryptable = info.get("min_decryption_version")
    if (
        type(latest) is not int
        or not isinstance(versions, dict)
        or type(available) is not int
        or available < 0
        or type(decryptable) is not int
        or decryptable < 0
    ):
        raise ValueError("Invalid OpenBao Transit key information")
    if (
        info.get("name") != name
        or info.get("type") != expected.type
        or latest < 1
        or str(latest) not in versions
        or info.get("soft_deleted") is not False
    ):
        return "recover"
    # Rotation may raise the encryption minimum without blocking old ciphertext.
    minimum = max(available, decryptable)
    for version in expected.required_versions:
        if not minimum <= version <= latest or str(version) not in versions:
            return "recover"
    return "present"


def password(client: openbao.Client, key: str, spec: Generate) -> str:
    """Only a stored, correctly encoded source can supply a derivation."""
    result = client.request("GET", data_path(key))
    match result:
        case {"data": {"data": {"value": str() as value}}}:
            if spec.format == "hex":
                valid = len(value) == 2 * spec.bytes and re.fullmatch(
                    r"[a-f0-9]+", value
                )
            else:
                valid = len(value) == (8 * spec.bytes + 5) // 6 and re.fullmatch(
                    r"[A-Za-z0-9_-]+", value
                )
            if valid:
                return value
        case _:
            pass
    raise ValueError("Invalid generated password")


def verifier(value: str, username: str, cost: int) -> str:
    htpasswd = shutil.which("htpasswd")
    if htpasswd is None:
        raise ValueError("Missing htpasswd")
    output = (
        subprocess.run(
            [htpasswd, "-niB", "-C", str(cost), username],
            input=value.encode("ascii") + b"\n",
            capture_output=True,
            check=True,
            timeout=30,
        )
        .stdout.decode("ascii")
        .rstrip("\n")
    )
    if not re.fullmatch(
        rf"{re.escape(username)}:\$2[aby]\${cost:02d}\$[./A-Za-z0-9]{{53}}", output
    ):
        raise ValueError("Invalid htpasswd output")
    return output + "\n"


def candidate(
    client: openbao.Client, entry: Declaration, inventory: Inventory
) -> dict[str, str]:
    """Called only after checking the target and its dependencies."""
    spec = entry.provision
    if isinstance(spec, Generate):
        generate = secrets.token_hex if spec.format == "hex" else secrets.token_urlsafe
        return {"value": generate(spec.bytes)}
    if isinstance(spec, Derive):
        source = inventory.openbao[f"workload-kv/{spec.source}"].provision
        if isinstance(source, Generate):
            value = password(client, spec.source, source)
            return {"htpasswd": verifier(value, spec.username, spec.cost)}
    raise ValueError("Unsupported seed operation")


def create(client: openbao.Client, key: str, data: dict[str, str]) -> str:
    """Create one missing KV entry. Never retry a rejected write."""
    try:
        client.request("POST", data_path(key), {"options": {"cas": 0}, "data": data})
    except openbao.APIError as error:
        # Another seed invocation may have created it first.
        if error.status not in (400, 403) or state(client, key) != "present":
            raise
        return "present"
    return "created"
