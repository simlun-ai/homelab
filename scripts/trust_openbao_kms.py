"""Manage a Talos Transit key, adapter access and independent recovery checks."""

import argparse
import base64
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
from homelab.secret_inventory import Inventory, Transit, TransitCheck, load_inventory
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


def confirm(phrase: str, warning: str) -> None:
    with (
        open("/dev/tty", "w", encoding="utf-8") as prompt,
        open("/dev/tty", encoding="utf-8") as terminal,
    ):
        print(
            f"{warning}\nType '{phrase}' to continue: ",
            file=prompt,
            end="",
            flush=True,
        )
        if terminal.readline().rstrip("\n") != phrase:
            raise trust.secrets.PreflightError("Enrollment cancelled.")


def confirm_creation(name: str) -> None:
    confirm(
        f"create transit/{name}",
        "First enrollment only. If this key ever existed, stop and restore OpenBao.",
    )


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


def require_key(client: openbao.Client, name: str, spec: Transit) -> None:
    if not mounted(client, "sys/mounts", "transit", "transit") or (
        transit_state(client, name, spec) != "present"
    ):
        raise trust.secrets.PreflightError(
            f"Cannot verify transit/{name} and its required versions. Investigate recovery."
        )


def adapter_policy(name: str) -> str:
    return (
        f'path "transit/encrypt/{name}" {{ capabilities = ["update"] }}\n'
        f'path "transit/decrypt/{name}" {{ capabilities = ["update"] }}\n'
    )


def configure_auth(client: openbao.Client, name: str, spec: Transit) -> None:
    require_key(client, name, spec)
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
        {"policy": adapter_policy(name)},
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


def check_message(check: TransitCheck) -> str:
    message = f"homelab transit recovery check/{check.name}/v{check.version}"
    return base64.b64encode(message.encode("ascii")).decode("ascii")


def validate_ciphertext(check: TransitCheck, ciphertext: str) -> None:
    prefix = f"vault:v{check.version}:"
    if ciphertext.startswith(prefix):
        try:
            if base64.b64decode(ciphertext[len(prefix) :], validate=True):
                return
        except ValueError:
            pass
    raise trust.secrets.PreflightError(
        f"Invalid test ciphertext for {check.name} v{check.version}."
    )


def check_path(check: TransitCheck) -> Path:
    path = trust.RECORDS / Path(check.record.file).name
    trust.secrets.require_private_repository(record=path)
    return path


def recover_check(check: TransitCheck, unwrap: str) -> str:
    path = check_path(check)
    if path.is_symlink() or not path.is_file():
        raise trust.secrets.PreflightError(
            f"Recover the original {path.name} from private records."
        )
    print(
        f"Touch the YubiKey to recover the {check.name} v{check.version} test ciphertext.",
        flush=True,
    )
    with trust.secrets.hsm_progress_terminal() as tty:
        ciphertext = trust.secrets.recover_bundle(
            unwrap, record=path, key_id=check.record.key_id, stderr=tty
        ).decode("ascii")
    validate_ciphertext(check, ciphertext)
    return ciphertext


def check_decryption(
    client: openbao.Client, check: TransitCheck, ciphertext: str
) -> None:
    result = client.request(
        "POST", f"transit/decrypt/{check.name}", {"ciphertext": ciphertext}
    )
    match result:
        case {"data": {"plaintext": str() as value}} if value == check_message(check):
            return
        case _:
            raise trust.secrets.PreflightError(
                f"Decryption check failed for {check.name} v{check.version}."
            )


def missing_check(check: TransitCheck) -> bool:
    path = check_path(check)
    if os.path.lexists(path):
        return False
    history = subprocess.run(
        [
            "git",
            "-C",
            str(path.parent),
            "log",
            "--all",
            "-1",
            "--format=%H",
            "--",
            path.name,
        ],
        capture_output=True,
        check=True,
        timeout=10,
    )
    if history.stdout:
        raise trust.secrets.PreflightError(f"Recover {path.name} from private history.")
    return True


def enroll_checks(
    client: openbao.Client, name: str, spec: Transit, unwrap: str
) -> None:
    require_key(client, name, spec)
    # Transit can create missing keys on encrypt. Use only the adapter's update grants.
    policy = openbao.read_data(client, f"sys/policies/acl/{name}")
    if policy is None or policy.get("policy") != adapter_policy(name):
        raise trust.secrets.PreflightError(f"Review the adapter policy for {name}.")
    scoped = openbao.Client(trust.issue_batch_token(client, name))
    missing: list[TransitCheck] = []
    for version in spec.required_versions:
        check = TransitCheck(name, version)
        if missing_check(check):
            missing.append(check)
            continue
        check_decryption(scoped, check, recover_check(check, unwrap))
        print(f"UNCHANGED  {check.record.file}")

    for check in missing:
        path = check_path(check)
        confirm(
            f"enroll {name} v{check.version}",
            f"Only on the original key. If {path.name} ever existed, recover it from private history.",
        )
        result = scoped.request(
            "POST",
            f"transit/encrypt/{name}",
            {"plaintext": check_message(check), "key_version": check.version},
        )
        match result:
            case {"data": {"ciphertext": str() as ciphertext}}:
                validate_ciphertext(check, ciphertext)
            case _:
                raise trust.secrets.PreflightError("Missing Transit test ciphertext.")
        check_decryption(scoped, check, ciphertext)
        wrap = trust.secrets.executable(
            Path(sys.executable).with_name("homelab-wrap"), "homelab-wrap"
        )
        print(f"Touch the YubiKey to wrap {path.name}.", flush=True)
        with trust.secrets.hsm_progress_terminal() as tty:
            trust.secrets.wrap_bundle(
                ciphertext.encode("ascii"),
                wrap,
                record=path,
                key_id=check.record.key_id,
                stderr=tty,
            )
        if recover_check(check, unwrap) != ciphertext:
            raise trust.secrets.PreflightError(
                f"Independent recovery failed for {path.name}."
            )
        print(f"CREATED    {check.record.file}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "auth", "recovery-enroll"))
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
        elif args.action == "recovery-enroll":
            enroll_checks(client, name, spec, unwrap)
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
