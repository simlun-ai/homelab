"""Check or seed Trust's OpenBao workload secret inventory."""

import argparse
import json
import re
import secrets as random
import subprocess
import sys
from http.client import HTTPException
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_clients
import trust_openbao  # noqa: E402
from homelab import openbao, openbao_inventory
from homelab.secret_inventory import Generate

INVENTORY = trust_clients.SCOPE / "openbao/inventory.json"
# OpenBao declaration: secrets/openbao/workload-kv/trust/zot/publisher-password.yaml
ZOT_PASSWORD = "trust/zot/publisher-password"
# OpenBao declaration: secrets/openbao/workload-kv/trust/zot/publisher-verifier.yaml
ZOT_VERIFIER = "trust/zot/publisher-verifier"


def inventory(path: Path) -> dict[str, str]:
    document: object = json.loads(path.read_text())
    match document:
        case {"secrets": entries} if isinstance(entries, list):  # pyright: ignore[reportUnknownVariableType]
            ...
        case _:
            raise ValueError("Invalid OpenBao inventory")
    result: dict[str, str] = {}
    for entry in cast(list[object], entries):
        match entry:
            case {"path": str() as key, "strategy": str() as strategy}:
                if (
                    not re.fullmatch(r"trust/(?:[a-z0-9-]+/)*[a-z0-9-]+", key)
                    or key in result
                    or strategy
                    not in (
                        "generate",
                        "operator-input",
                        "restore",
                        "zot-password",
                        "zot-htpasswd",
                    )
                    or (strategy == "zot-password" and key != ZOT_PASSWORD)
                    or (strategy == "zot-htpasswd" and key != ZOT_VERIFIER)
                ):
                    raise ValueError("Invalid or duplicate OpenBao inventory entry")
                result[key] = strategy
            case _:
                raise ValueError("Invalid OpenBao inventory entry")
    return result


def zot_password(client: openbao.Client) -> str:
    return openbao_inventory.password(client, ZOT_PASSWORD, Generate("base64url", 32))


def populate(client: openbao.Client, entries: dict[str, str], *, seed: bool) -> bool:
    ready = True
    for key, strategy in entries.items():
        status = openbao_inventory.state(client, key)
        if (
            status == "missing"
            and strategy == "zot-password"
            and openbao_inventory.state(client, ZOT_VERIFIER) != "missing"
        ):
            status = "recover"
        if (
            status == "missing"
            and strategy == "zot-htpasswd"
            and openbao_inventory.state(client, ZOT_PASSWORD) != "present"
        ):
            status = "waiting-for-password"
        if (
            status == "missing"
            and strategy in ("generate", "zot-password", "zot-htpasswd")
            and seed
        ):
            field, value = (
                (
                    "htpasswd",
                    openbao_inventory.verifier(zot_password(client), "publisher", 12),
                )
                if strategy == "zot-htpasswd"
                else ("value", random.token_urlsafe(32))
            )
            status = openbao_inventory.create(client, key, {field: value})
        if status == "missing" and strategy in ("operator-input", "restore"):
            status = strategy
        print(f"{key}: {status}")
        ready = status in ("present", "created") and ready
    return ready


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("check", "seed", "zot-publisher", "ui-token")
    )
    args = parser.parse_args()
    try:
        trust_openbao.secrets.harden()
        if args.action == "ui-token":
            try:
                trust_openbao.secrets.require_pipe()
            except ValueError:
                print(
                    "Pipe openbao-ui-token to your clipboard command.",
                    file=sys.stderr,
                )
                return 1
            print(
                trust_openbao.operator_token(
                    "root",
                    type="service",
                    ttl="1h",
                    explicit_max_ttl="1h",
                    renewable=False,
                ),
                flush=True,
            )
            return 0
        if args.action == "zot-publisher":
            trust_openbao.secrets.require_pipe()
            token = trust_openbao.operator_token("trust-zot-publisher")
            print(zot_password(openbao.Client(token)))
            return 0
        entries = inventory(INVENTORY)
        client = openbao.Client(
            trust_openbao.operator_token(f"trust-workload-{args.action}")
        )
        return 0 if populate(client, entries, seed=args.action == "seed") else 1
    except openbao.APIError as error:
        print(str(error), file=sys.stderr)
    except (ValueError, subprocess.SubprocessError):
        print(
            "OpenBao inventory operation stopped. Check the credential, htpasswd, and the runbook.",
            file=sys.stderr,
        )
    except (HTTPException, OSError, RuntimeError, KeyboardInterrupt):
        print(
            "OpenBao inventory operation stopped. Check setup and the runbook.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
