"""Offline native Trust install and credential checks using only disposable inputs."""

import argparse
import hashlib
import hmac
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import cast
from unittest.mock import patch

import yaml
from homelab_secrets import wrapping
from homelab_secrets.cli import FAKE_ROOT, fake_responder

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trust_talos_admin as admin
import trust_talos_config as config
import trust_talos_secrets as secrets
from homelab.talos import credentials
from homelab.talos.authority import decode, field, load, talos_ca
from rehearsal_swap import mock_swap_if_active

TEST_KEY_ID = "homelab/v1/trust/talos/rehearsal/r1"


@contextmanager
def disposable_record() -> Generator[Path]:
    """Create and clean up an isolated repository containing ciphertext only."""
    print("Preparing isolated ciphertext repository.", flush=True)
    with tempfile.TemporaryDirectory(prefix="trust-talos-test-") as directory:
        root = Path(directory)
        record = root / "secrets/wrapped/disposable.json"
        record.parent.mkdir(parents=True)
        for repository in (root, record.parent):
            subprocess.run(
                ["git", "init", "--quiet", str(repository)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=10,
            )
        # An index-only gitlink fixture; no commits, remotes or real records.
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "update-index",
                "--add",
                "--cacheinfo",
                "160000," + "1" * 40 + ",secrets/wrapped",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=10,
        )
        secrets.require_private_repository(root=root, record=record)
        yield record


def validate_configuration(talosctl: str) -> None:
    print("Checking sealed anonymous memory descriptors.", flush=True)
    try:
        with config.memory_file(b""):
            pass
    except (AttributeError, OSError, RuntimeError):
        raise secrets.PreflightError("Linux sealed memfd support is required") from None
    print("Generating disposable secrets in memory.", flush=True)
    bundle = secrets.generate(talosctl)
    print(
        "Generating disposable configurations from the public Trust bundle.",
        flush=True,
    )
    machine = config.generate(talosctl, bundle, "controlplane")
    config.validate_machine(talosctl, machine)
    install = config.generate(talosctl, bundle, "controlplane", install=True)
    config.validate_machine(talosctl, install)
    print("PASS: native strict metal-mode validation of generated configuration.")
    try:
        config.generate(talosctl, b"invalid disposable bundle", "controlplane")
    except RuntimeError:
        pass
    else:
        raise ValueError("Native generation accepted invalid supplied secrets")
    print("PASS: invalid supplied secrets are rejected without implicit regeneration.")
    print(
        "Generating Talos administration credentials twice from the same bundle.",
        flush=True,
    )
    client = config.generate(talosctl, bundle, "talosconfig")
    config.validate_client(talosctl, client)
    renewed = config.generate(talosctl, bundle, "talosconfig")
    config.validate_client(talosctl, renewed)
    if client == renewed:
        raise ValueError("Expected newly issued administration credentials")
    print("PASS: native Talos administration credential issuance and reissuance.")
    print("PASS: sealed descriptors closed; no named plaintext files created.")


def validate_credentials(talosctl: str, root: Path) -> None:
    print("Generating a disposable CA with native Talos tooling on tmpfs.", flush=True)
    with credentials.ram_directory(root) as (path, fd):
        credentials.run_native(
            talosctl, ["gen", "ca", "--organization", "ca"], path, fd
        )
        ca_crt = credentials.read_file(path / "ca.crt")
        ca_key = credentials.read_file(path / "ca.key")
    print(
        "Issuing an eight-hour administration credential from the supplied CA.",
        flush=True,
    )
    credentials.issue(talosctl, ca_crt, ca_key, root, context=config.CLUSTER)
    print(
        "PASS: issuer signature, client key, os:admin role, client-auth usage and eight-hour expiry."
    )
    print("PASS: native talosconfig assembly and inspection; RAM workspaces removed.")


def client_material(client: bytes) -> tuple[bytes, bytes, bytes]:
    context = field(field(load(client), "contexts"), config.CLUSTER)
    return (
        decode(field(context, "ca")),
        decode(field(context, "crt")),
        decode(field(context, "key")),
    )


def prepare(talosctl: str, bundle: bytes, root: Path) -> bytes:
    ca_crt, ca_key = talos_ca(bundle)
    print("Generating and validating configuration from recovered secrets.", flush=True)
    machine = config.generate(talosctl, bundle, "controlplane")
    config.validate_machine(talosctl, machine)
    # Native generation can emit additional Talos documents. Read only the
    # validated v1alpha1 machine document when checking the issuing authority.
    documents: list[object] = list(yaml.safe_load_all(machine))
    machines = [
        cast(dict[str, object], doc)
        for doc in documents
        if isinstance(doc, dict)
        and cast(dict[str, object], doc).get("version") == "v1alpha1"
    ]
    if len(machines) != 1:
        raise ValueError("Expected one machine configuration")
    machine_ca = field(field(machines[0], "machine"), "ca")
    if not hmac.compare_digest(decode(field(machine_ca, "crt")), ca_crt):
        raise ValueError("Generated machine has a different Talos authority")
    print("PASS: native strict metal validation and recovered machine authority.")
    client = credentials.issue(talosctl, ca_crt, ca_key, root, context=config.CLUSTER)
    if not hmac.compare_digest(client_material(client)[0], ca_crt):
        raise ValueError("Client configuration has a different Talos authority")
    return client


def exercise(talosctl: str, root: Path, recover: Callable[[], bytes]) -> None:
    bundle = recover()
    digest = hashlib.sha256(bundle).digest()
    first = client_material(prepare(talosctl, bundle, root))
    del bundle
    print("Recovering the same wrapped bundle for fresh credentials.", flush=True)
    bundle = recover()
    if not hmac.compare_digest(hashlib.sha256(bundle).digest(), digest):
        raise ValueError("Repeated recovery changed the bootstrap bundle")
    second = client_material(prepare(talosctl, bundle, root))
    if not hmac.compare_digest(first[0], second[0]):
        raise ValueError("Reissuance changed the Talos authority")
    if hmac.compare_digest(first[1], second[1]) or hmac.compare_digest(
        first[2], second[2]
    ):
        raise ValueError("Reissuance reused client certificate or key")
    print(
        "PASS: fresh eight-hour clients from repeated recovery of the same authority."
    )


def validate_recovery(talosctl: str, root: Path) -> None:
    # Fail before asking for token touches if the protected workspace is unavailable.
    with credentials.ram_directory(root):
        pass
    with disposable_record() as record:
        plaintext = secrets.generate(talosctl)
        digest = hashlib.sha256(plaintext).digest()
        secrets.wrap_bundle(plaintext, "unused", record=record, key_id=TEST_KEY_ID)
        del plaintext
        encoded = record.read_bytes()

        def recover() -> bytes:
            recovered = secrets.recover_bundle(
                "unused", record=record, key_id=TEST_KEY_ID
            )
            if not hmac.compare_digest(hashlib.sha256(recovered).digest(), digest):
                raise ValueError("Recovered bundle differs from wrapped input")
            return recovered

        exercise(talosctl, root, recover)
        if record.read_bytes() != encoded:
            raise ValueError("Recovery modified the wrapped record")
    print("PASS: temporary ciphertext repository and RAM workspaces removed.")


def validate_admin(talosctl: str, root: Path) -> None:
    with credentials.ram_directory(root):
        pass
    with disposable_record() as record:
        print(
            "Generating a disposable authority for administration rehearsal.",
            flush=True,
        )
        bundle = secrets.generate(talosctl)
        secrets.wrap_bundle(bundle, "unused", record=record, key_id=TEST_KEY_ID)
        del bundle
        before = record.read_bytes()
        admin.inspect(
            talosctl,
            "unused",
            root,
            repo=record.parents[2],
            record=record,
            key_id=TEST_KEY_ID,
        )
        if record.read_bytes() != before:
            raise ValueError("Administration changed the authority record")
    print("PASS: disposable administration rehearsal complete; ciphertext removed.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--talosctl", type=Path, required=True)
    parser.add_argument("--ram-root", type=Path, required=True)
    args = parser.parse_args()
    with mock_swap_if_active("homelab_secrets.swap.require_safe_swap"):
        secrets.harden()
    talosctl = secrets.executable(args.talosctl, "talosctl")
    validate_configuration(talosctl)
    validate_credentials(talosctl, args.ram_root)
    with fake_responder() as respond:

        def wrap(
            plaintext: bytes,
            _cli: str,
            *,
            record: Path,
            key_id: str,
            stderr: int = subprocess.DEVNULL,
        ) -> None:
            encoded = wrapping.wrap(plaintext, key_id, FAKE_ROOT, 1, respond)
            with record.open("xb") as output:
                output.write(encoded)

        def unwrap(
            _cli: str, *, record: Path, key_id: str, stderr: int = subprocess.DEVNULL
        ) -> bytes:
            return wrapping.unwrap(record.read_bytes(), key_id, FAKE_ROOT, respond)

        with (
            patch.object(secrets, "wrap_bundle", wrap),
            patch.object(secrets, "recover_bundle", unwrap),
        ):
            validate_recovery(talosctl, args.ram_root)
            validate_admin(talosctl, args.ram_root)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Native Trust checks failed; details suppressed.", file=sys.stderr)
        raise SystemExit(1) from None
