"""OpenBao inventory permissions and KV v2 operations shared by all clusters."""

import json
from typing import cast

from homelab import openbao
from homelab.secret_inventory import Derive, Generate, Inventory, Transit


def metadata_path(key: str) -> str:
    return f"workload-kv/metadata/{key}"


def data_path(key: str) -> str:
    return f"workload-kv/data/{key}"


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
            check.append(f'path "transit/keys/{key}" {{ capabilities = ["read"] }}\n')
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


def state(client: openbao.Client, key: str) -> str:
    """Inspect a mount-relative KV path without reading its value."""
    try:
        result = client.request("GET", metadata_path(key))
    except openbao.APIError as error:
        if error.status == 404:
            return "missing"
        raise
    match result:
        case {
            "data": {
                "current_version": int() as version,
                "versions": versions,  # pyright: ignore[reportUnknownVariableType]
            }
        } if type(version) is int and version > 0 and isinstance(versions, dict):
            # JSON object keys are strings, including the KV version number.
            current = cast(dict[str, object], versions).get(str(version))
            match current:
                case {"destroyed": False, "deletion_time": ""}:
                    return "present"
                case {"destroyed": bool(), "deletion_time": str()}:
                    return "recover"
                case _:
                    pass
        case {"data": {"current_version": int() as version}} if (
            type(version) is int and version == 0
        ):
            return "missing"
        case _:
            pass
    raise ValueError("Invalid OpenBao KV metadata")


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
