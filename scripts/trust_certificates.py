"""Build the public certificate inventory used by Trust workloads and OpenBao."""

import json
import re
from typing import TypedDict, TypeGuard, cast

import trust_clients


class Publisher(TypedDict):
    dnsNames: list[str]
    remoteKey: str


def valid_names(value: object) -> TypeGuard[list[str]]:
    return (
        bool(value)
        and isinstance(value, list)
        and all(
            isinstance(host, str) and host.strip() for host in cast(list[object], value)
        )
    )


def publishers() -> dict[str, Publisher]:
    path = trust_clients.SCOPE / "tofu-workload/certificate-publishers.json"
    result: dict[str, Publisher] = {}
    for entry in json.loads(path.read_text()):
        cluster, service = entry["cluster"], entry["service"]
        name = f"cert-{cluster}-{service}"
        # These identifiers also become literal OpenBao policy path segments.
        if len(name) > 53 or not all(
            re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", part)
            for part in (cluster, service)
        ):
            raise ValueError(f"Invalid certificate publisher name {name}")
        if name in result:
            raise ValueError(f"Duplicate certificate publisher {name}")
        names = entry["dnsNames"]
        if not valid_names(names):
            raise ValueError(f"Expected DNS names for {name}")
        result[name] = {"dnsNames": names, "remoteKey": f"{cluster}/{service}/tls"}
    return result


def policy_args() -> list[str]:
    """Pass namespace and KV key pairs to the workload bootstrap script."""
    args: list[str] = []
    for name, config in publishers().items():
        args.extend((name, config["remoteKey"]))
    return args
