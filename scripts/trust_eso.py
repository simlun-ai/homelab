"""Plan and verify Trust's dedicated JWT mount for Backup ESO readers."""

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import backup_talos_install as backup
from homelab.openbao_consumers import Consumer, load_consumers
from homelab.talos.jwt_issuer import verification_keys

LOGIN = """IFS= read -r BAO_TOKEN
export BAO_TOKEN BAO_ADDR=https://127.0.0.1:8200
export BAO_TLS_SERVER_NAME=bao.k8s-aux.simlun.se BAO_DISABLE_REDIRECTS=1
exec bao "$@"
"""


@dataclass(frozen=True)
class Change:
    args: tuple[str, ...]
    payload: str = ""


class Bao:
    def __init__(self, command: list[str], fd: int, token: bytes):
        self.command = command
        self.fd = fd
        self.token = token

    def run(self, *args: str, payload: str = "") -> bytes:
        result = subprocess.run(
            [*self.command, "-i", "--", "sh", "-ec", LOGIN, "bootstrap", *args],
            input=self.token + b"\n" + payload.encode(),
            pass_fds=(self.fd,),
            capture_output=True,
            timeout=30,
        )
        if result.returncode:
            # OpenBao CLI returns 2 for an empty role list or an unconfigured mount.
            if result.returncode == 2 and (
                (
                    args[:2] == ("list", "-format=json")
                    and result.stdout.strip() == b"{}"
                )
                or (
                    args[:2] == ("read", "-format=json")
                    and args[-1].endswith("/config")
                    and b"No value found at" in result.stderr
                )
            ):
                return b"{}"
            raise RuntimeError(
                f"OpenBao command failed: {args[0]} {args[-1] if args[-1] != '-' else args[-2]}"
            )
        return result.stdout

    def read(self, path: str) -> dict[str, object]:
        return cast(
            dict[str, object],
            json.loads(self.run("read", "-format=json", path)).get("data", {}),
        )


def marker(mount: str, name: str) -> str:
    return f"# Managed by homelab for {mount}/{name}\n"


def policy(reader: Consumer) -> str:
    paths = [
        "auth/token/lookup-self",
        *(f"workload-kv/data/{key}" for key in reader.read),
    ]
    return marker(reader.mount, reader.name) + "".join(
        f'path "{path}" {{ capabilities = ["read"] }}\n' for path in paths
    )


def role(reader: Consumer) -> dict[str, object]:
    return {
        "role_type": "jwt",
        "user_claim": "sub",
        "bound_subject": reader.subject,
        "bound_audiences": [reader.audience],
        "token_policies": [reader.policy],
        "token_ttl": 300,
        "token_max_ttl": 300,
        "token_type": "batch",
        "token_no_default_policy": True,
    }


def plan(bao: Bao, cluster: Path, issuer: str) -> list[Change]:
    readers = load_consumers(cluster)
    mount_name = f"{cluster.name}-eso"
    description = f"Managed by homelab for {cluster.name} ESO readers"
    config_path = f"auth/{mount_name}/config"
    role_path = f"auth/{mount_name}/role"
    keys = verification_keys(cluster / "openbao/jwt-issuer.json", issuer)
    config = {
        "bound_issuer": issuer,
        "jwt_supported_algs": ["RS256"],
        "jwt_validation_pubkeys": keys,
    }
    changes: list[Change] = []
    mounts = json.loads(bao.run("auth", "list", "-format=json"))
    mount = mounts.get(mount_name + "/")
    roles: dict[str, dict[str, object]] = {}
    if mount is None:
        changes.append(
            Change(
                (
                    "auth",
                    "enable",
                    f"-path={mount_name}",
                    f"-description={description}",
                    "jwt",
                )
            )
        )
        current = {}
    else:
        if mount["type"] != "jwt" or mount["description"] != description:
            raise ValueError("Refusing to take over an existing auth mount")
        current = bao.read(config_path)
        for name in json.loads(bao.run("list", "-format=json", role_path)):
            if not re.fullmatch(r"[a-z0-9-]+", name):
                raise ValueError("Unexpected JWT role name")
            roles[name] = bao.read(f"{role_path}/{name}")

    policies: dict[str, str] = {}
    for name in json.loads(bao.run("policy", "list", "-format=json")):
        if not name.startswith(mount_name + "-"):
            continue
        short = name.removeprefix(mount_name + "-")
        if not re.fullmatch(r"[a-z0-9-]+", short):
            raise ValueError("Unexpected policy name")
        text = bao.read(f"sys/policies/acl/{name}")["policy"]
        if not isinstance(text, str) or not text.startswith(marker(mount_name, short)):
            raise ValueError("Unmanaged policy in the reserved prefix")
        policies[short] = text

    for name, existing in roles.items():
        if name not in policies or existing.get("token_policies") != [
            f"{mount_name}-{name}"
        ]:
            raise ValueError("Unmanaged role in the dedicated JWT mount")
        if name not in readers:
            changes.append(Change(("delete", f"{role_path}/{name}")))
    for name in sorted(policies.keys() - readers.keys()):
        changes.append(Change(("policy", "delete", f"{mount_name}-{name}")))

    if any(current.get(k) != v for k, v in config.items()):
        changes.append(Change(("write", config_path, "-"), json.dumps(config)))
    for name, reader in readers.items():
        rules = policy(reader)
        if policies.get(name) != rules:
            changes.append(Change(("policy", "write", reader.policy, "-"), rules))
        desired = role(reader)
        if any(roles.get(name, {}).get(k) != v for k, v in desired.items()):
            changes.append(
                Change(("write", f"{role_path}/{name}", "-"), json.dumps(desired))
            )
    return changes


def reconcile(bao: Bao, *, bootstrap: Callable[[], None] | None = None) -> None:
    issuer = f"https://{backup.NODE}:6443"
    changes = plan(bao, backup.SCOPE, issuer)
    print(f"Backup ESO issuer {issuer} (RS256)", flush=True)
    for change in changes:
        print("Planned OpenBao operation", *change.args, flush=True)
        if change.payload:
            if change.args[1].endswith("/config"):
                print(
                    "Verification keys from clusters/backup/openbao/jwt-issuer.json",
                    flush=True,
                )
            else:
                print(change.payload, flush=True)
    if bootstrap is None:
        print(f"Backup ESO preview complete. {len(changes)} planned operations.")
        return
    bootstrap()
    for change in changes:
        bao.run(*change.args, payload=change.payload)
    if plan(bao, backup.SCOPE, issuer):
        raise RuntimeError("OpenBao readback differs from the inventory")
    print("PASS: Backup ESO issuer, roles and policies match the inventory.")
