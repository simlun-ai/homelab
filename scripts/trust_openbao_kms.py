"""Enroll a Talos Transit key or reconcile the adapter's OpenBao access."""

import argparse
import os
import subprocess
import sys
from collections.abc import Sequence
from http.client import HTTPException
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_openbao as trust
from homelab import openbao
from homelab.openbao_inventory import transit_path, transit_state
from homelab.secret_inventory import Inventory, Transit, load_inventory
from homelab.secret_references import KMS_REGISTRY


def registered_key(inventory: Inventory, cluster: str) -> tuple[str, Transit]:
    # Inventory validation checks both the cluster's declaredIn and the reverse link.
    # OpenBao declaration: secrets/openbao/transit/talos-backup.yaml
    for logical, entry in inventory.openbao.items():
        if isinstance(entry.provision, Transit) and KMS_REGISTRY in entry.used_by:
            name = logical.removeprefix("transit/")
            if name == f"talos-{cluster}":
                return name, entry.provision
    raise trust.secrets.PreflightError(
        f"Set KMS_CLUSTER to a cluster in {KMS_REGISTRY}."
    )


def mounted(client: openbao.Client, path: str, name: str, engine: str) -> bool:
    mounts = openbao.read_data(client, path)
    if mounts is None:
        raise trust.secrets.PreflightError(f"Cannot inspect {path}.")
    if name + "/" not in mounts:
        return False
    match mounts[name + "/"]:
        case {"type": str() as actual} if actual == engine:
            return True
        case _:
            raise trust.secrets.PreflightError(f"Expected {engine} at {path}/{name}.")


def confirm_creation(name: str) -> None:
    phrase = f"create transit/{name}"
    with (
        open("/dev/tty", "w", encoding="utf-8") as prompt,
        open("/dev/tty", encoding="utf-8") as terminal,
    ):
        print(
            "First enrollment only. If this key ever existed, stop and restore OpenBao.\n"
            f"Type '{phrase}' to create a new key: ",
            file=prompt,
            end="",
            flush=True,
        )
        if terminal.readline().rstrip("\n") != phrase:
            raise trust.secrets.PreflightError("Key creation cancelled.")


def create(client: openbao.Client, name: str, spec: Transit) -> None:
    enabled = mounted(client, "sys/mounts", "transit", "transit")
    if enabled:
        state = transit_state(client, name, spec)
        if state == "present":
            print(f"UNCHANGED  transit/{name}")
            return
        if state != "missing":
            raise trust.secrets.PreflightError(
                f"Investigate recovery of transit/{name}."
            )
    if spec.required_versions != (1,):
        raise trust.secrets.PreflightError(
            f"A new key cannot supply the required versions of transit/{name}. Restore OpenBao."
        )
    confirm_creation(name)
    if not enabled:
        client.request("POST", "sys/mounts/transit", {"type": "transit"})
    # The operator may have spent time reviewing the enrollment prompt.
    if not mounted(client, "sys/mounts", "transit", "transit") or (
        transit_state(client, name, spec) != "missing"
    ):
        raise trust.secrets.PreflightError(
            "Key state changed during confirmation. Review it."
        )
    client.request("POST", transit_path(name), {"type": spec.type})
    if transit_state(client, name, spec) != "present":
        raise trust.secrets.PreflightError(
            f"Could not verify transit/{name} after enrollment."
        )
    print(f"CREATED    transit/{name}")


def reconcile(client: openbao.Client, path: str, desired: dict[str, object]) -> None:
    def matches() -> bool:
        current = openbao.read_data(client, path)
        return current is not None and all(
            current.get(k) == v for k, v in desired.items()
        )

    if matches():
        print(f"UNCHANGED  {path}")
        return
    client.request("POST", path, desired)
    if not matches():
        raise trust.secrets.PreflightError(f"OpenBao readback differs at {path}.")
    print(f"CONFIGURED {path}")


def configure_auth(client: openbao.Client, name: str, spec: Transit) -> None:
    if not mounted(client, "sys/mounts", "transit", "transit") or (
        transit_state(client, name, spec) != "present"
    ):
        raise trust.secrets.PreflightError(
            f"Cannot verify transit/{name} and its required versions. Investigate recovery."
        )
    if not mounted(client, "sys/auth", "talos-kms", "kubernetes"):
        client.request("POST", "sys/auth/talos-kms", {"type": "kubernetes"})
    reconcile(
        client,
        "auth/talos-kms/config",
        {
            "kubernetes_host": "https://kubernetes.default.svc:443",
        },
    )
    reconcile(
        client,
        f"sys/policies/acl/{name}",
        {
            "policy": (
                f'path "transit/encrypt/{name}" {{ capabilities = ["update"] }}\n'
                f'path "transit/decrypt/{name}" {{ capabilities = ["update"] }}\n'
            ),
        },
    )
    reconcile(
        client,
        f"auth/talos-kms/role/{name}",
        {
            "bound_service_account_names": [name],
            "bound_service_account_namespaces": ["talos-kms"],
            "bound_service_account_namespace_selector": "",
            "audience": name,
            "token_policies": [name],
            "token_no_default_policy": True,
            "token_type": "batch",
            "token_ttl": 300,
            "token_max_ttl": 300,
        },
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "auth"))
    args = parser.parse_args(argv)
    try:
        trust.secrets.harden()
        try:
            inventory = load_inventory()
        except (OSError, ValueError):
            raise trust.secrets.PreflightError(
                "Run make -C secrets validate."
            ) from None
        name, spec = registered_key(inventory, os.environ.get("KMS_CLUSTER", ""))
        unwrap = trust.secrets.executable(
            Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
        )
        with trust.secrets.hsm_progress_terminal() as tty:
            client = openbao.Client(trust.bootstrap_token(unwrap, tty).decode("ascii"))
        if args.action == "create":
            create(client, name, spec)
        else:
            configure_auth(client, name, spec)
        return 0
    except trust.secrets.PreflightError as error:
        print(f"OpenBao KMS stopped. {error}", file=sys.stderr)
    except openbao.APIError as error:
        print(str(error), file=sys.stderr)
    except (
        OSError,
        HTTPException,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ):
        print(
            "OpenBao KMS stopped. Check the key and grants before retrying.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
