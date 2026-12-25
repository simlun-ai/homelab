"""Authorize coordinator-local wrapped ACME state over verified SSH."""

import argparse
import base64
import hmac
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import trust_kms_acme_certbot as acme  # noqa: E402
import trust_talos_secrets as secrets  # noqa: E402
from homelab.record_store import require_store  # noqa: E402
from trust_kms_acme_profile import EMAIL, TOKEN, profile  # noqa: E402
from trust_kms_acme_record import current_bytes, digest  # noqa: E402
from trust_kms_acme_state import LIMIT  # noqa: E402
from trust_kms_tls_payload import identity, payload  # noqa: E402

COORDINATOR = "administrator@ups-aux.k8s-aux.lundmark.internal"
IDENTITY = secrets.ROOT / "support/ups/coordinator_ed25519.pub"
DNS_KEY_ID = "homelab/v1/support-aux/dns-api/cloudflare/r1"


def exchange(command: list[str], request: bytes, *, limit: int = LIMIT) -> bytes:
    incoming = os.memfd_create("acme-request", os.MFD_CLOEXEC)
    outgoing = os.memfd_create("acme-response", os.MFD_CLOEXEC)
    try:
        os.write(incoming, request)
        os.lseek(incoming, 0, os.SEEK_SET)
        subprocess.run(
            [
                "/usr/bin/ssh",
                "-T",
                "-o",
                "BatchMode=yes",
                "-o",
                "StrictHostKeyChecking=yes",
                "-o",
                "IdentitiesOnly=yes",
                "-o",
                "ForwardAgent=no",
                "-i",
                str(IDENTITY),
                COORDINATOR,
                shlex.join(["sudo", "-n", *command]),
            ],
            stdin=incoming,
            stdout=outgoing,
            check=True,
            timeout=200,
        )
        if os.fstat(outgoing).st_size > limit:
            raise ValueError("Oversized state")
        os.lseek(outgoing, 0, os.SEEK_SET)
        result = os.read(outgoing, limit + 1)
        return result
    finally:
        os.close(incoming)
        os.close(outgoing)


def crypt(tool: str, data: bytes, *, wrap: bool, environment: str = "staging") -> bytes:
    # The pinned CLIs require pipes on their secret-bearing streams. Their own
    # record/plaintext limits bound output; no filesystem paths are supplied.
    with secrets.hsm_progress_terminal() as terminal:
        output = subprocess.run(
            [
                tool,
                "--stdin",
                "--stdout",
                "--key-id",
                profile(environment).key_id,
                "--root-key",
                secrets.ROOT_KEY,
            ],
            input=data,
            stdout=subprocess.PIPE,
            stderr=terminal,
            check=True,
            timeout=180,
        ).stdout
    if not output or len(output) > (2 * LIMIT if wrap else LIMIT):
        raise ValueError("Invalid HSM output size")
    return output


def remote(
    email: str,
    token: bytes,
    state: bytes | None,
    *,
    saved: bytes | None = None,
    environment: str = "staging",
) -> bytes:
    request = json.dumps(
        {
            "email": email,
            "token": base64.b64encode(token).decode(),
            "state": None if state is None else base64.b64encode(state).decode(),
            "fullchain": None if saved is None else base64.b64encode(saved).decode(),
        }
    ).encode()
    command = ["/usr/local/sbin/trust-kms-acme-state", environment]
    if (
        environment == "production"
        and state is not None
        and acme.PRODUCTION_RENEWAL_PAUSED
    ):
        # Older coordinators reject the extra argument instead of running renew.
        command.append("verify-only")
    result = exchange(command, request)
    if not result:
        raise ValueError("Empty state")
    return result


def publish_remote(
    encoded: bytes | None,
    previous: bytes | None,
    *,
    environment: str = "staging",
    saved: bytes | None = None,
    fullchain: bytes | None = None,
) -> None:
    message = {"expected": digest(previous)}
    if encoded is not None:
        message["record"] = base64.b64encode(encoded).decode()
    if environment == "production":
        if fullchain is None:
            raise ValueError("Missing public certificate")
        acme.public_leaf(fullchain)
        message["expected_chain"] = digest(saved)
        message["fullchain"] = base64.b64encode(fullchain).decode()
    action = "save-chain" if encoded is None else "put"
    request = json.dumps(message).encode()
    if (
        exchange(
            ["/usr/local/sbin/trust-kms-acme-record", action, environment],
            request,
            limit=64,
        )
        != b"ok\n"
    ):
        raise ValueError("Publication not acknowledged")


def tls_status() -> dict[str, object]:
    return json.loads(
        exchange(["/usr/local/sbin/trust-kms-tls", "status"], b"", limit=4096)
    )


def activate_tls(
    encoded: bytes, expected: dict[str, object], *, fullchain: bytes
) -> None:
    instance = expected["instance"]
    if not isinstance(instance, str):
        raise ValueError()
    result = json.loads(
        exchange(
            ["/usr/local/sbin/trust-kms-tls", "authorize"],
            payload(encoded, instance, fullchain=fullchain),
            limit=4096,
        )
    )
    if (
        result.get("instance") != instance
        or result.get("tls_state") != "active"
        or result.get("kms_state") != "locked"
    ):
        raise ValueError()
    print("PASS: production TLS listener authorized; KMS remains locked.", flush=True)


def operate(
    mode: str,
    email: str,
    wrap: str,
    unwrap: str,
    import_record: Path | None = None,
    *,
    environment: str = "staging",
    authorize_tls: bool = False,
) -> None:
    selected = profile(environment)
    expected: dict[str, object] = {}
    generation = ""
    if authorize_tls:
        if environment != "production" or mode != "recover":
            raise ValueError("TLS requires production recovery")
        ready = json.loads(
            exchange(["/usr/local/sbin/trust-kms-renew", "status"], b"", limit=4096)
        )
        generation = ready.get("generation")
        expected = tls_status()
        if (
            expected.get("tls_state") != "disabled"
            or expected.get("kms_state") != "locked"
        ):
            raise ValueError("TLS authorization requires disabled TLS and locked KMS")
        if (
            not isinstance(generation, str)
            or not generation
            or expected.get("reload_supported") is not True
            or ready.get("production_renewal_paused")
            is not acme.PRODUCTION_RENEWAL_PAUSED
            or ready.get("mounted") is not False
            or ready.get("timer") != "inactive"
        ):
            print(
                "Check the installed listener and renewal units before authorizing.",
                file=sys.stderr,
            )
            raise ValueError()
    # Only the DNS credential belongs to the private repository.
    store = require_store(secrets.ROOT)
    print(f"Fetching coordinator-local wrapped {environment} state.", flush=True)
    action = "get-current" if environment == "production" else "get"
    if environment == "production" and mode == "recover":
        action = "recover-current"
    response = json.loads(
        exchange(
            ["/usr/local/sbin/trust-kms-acme-record", action, environment],
            b"",
            limit=3 * LIMIT,
        )
    )
    fetched = response["record"]
    saved = None
    if environment == "production" and response["fullchain"] is not None:
        saved = base64.b64decode(response["fullchain"], validate=True)
    previous = None if fetched is None else base64.b64decode(fetched, validate=True)
    if mode in ("init", "import") and previous is not None:
        raise ValueError("State exists; use recover or explicit recreate")
    if mode == "recover" and previous is None:
        raise ValueError("State missing; use init or explicit recreate")
    if mode == "import":
        if import_record is None or not import_record.is_absolute():
            raise ValueError("Supply an absolute ciphertext import path")
        encoded = current_bytes(import_record)
        if encoded is None:
            raise ValueError("Import record missing")
        print("Touch the YubiKey to verify the imported ACME record.", flush=True)
        plaintext = crypt(unwrap, encoded, wrap=False, environment=environment)
        if json.loads(plaintext)["format"] != selected.format:
            raise ValueError("Unexpected imported state")
        publish_remote(encoded, previous, environment=environment)
        print(
            "PASS: verified existing ciphertext imported to the coordinator; local files unchanged.",
            flush=True,
        )
        return
    state = None
    if mode == "recover":
        print(
            "Touch the YubiKey to recover the coordinator's selected ACME state.",
            flush=True,
        )
        state = crypt(unwrap, previous or b"", wrap=False, environment=environment)
    print("Touch the YubiKey to recover the Cloudflare token.", flush=True)
    with secrets.hsm_progress_terminal() as terminal:
        token = secrets.recover_bundle(
            unwrap,
            record=store / "ups-aux-cloudflare-dns-api.json",
            key_id=DNS_KEY_ID,
            stderr=terminal,
        )
    if not TOKEN.fullmatch(token):
        raise ValueError()
    if mode == "recreate":
        print(
            "Explicit recreation: previous ciphertext will be archived on the coordinator."
            if previous is not None
            else "Explicit recreation: previous state unavailable; nothing to archive.",
            flush=True,
        )
    # Recreation needs the old chain only for the compare-and-replace check.
    result = remote(
        email,
        token,
        state,
        saved=saved if state is not None else None,
        environment=environment,
    )
    if environment == "production" and state is not None:
        # Only the public chain crosses back from the transient recovery job.
        # Always deliver the TLS key from the authenticated workstation input.
        _, original = identity(state)
        acme.check_successor(original, result)
        publish_remote(
            None, previous, environment=environment, saved=saved, fullchain=result
        )
        if authorize_tls:
            activate_tls(state, expected, fullchain=result)
            request = json.dumps(
                {
                    "instance": expected["instance"],
                    "generation": generation,
                    "record": digest(previous),
                    "state": base64.b64encode(state).decode(),
                    "token": base64.b64encode(token).decode(),
                    "email": email,
                }
            ).encode()
            try:
                if (
                    exchange(
                        ["/usr/local/sbin/trust-kms-renew", "arm"],
                        request,
                        limit=64,
                    )
                    != b"ok\n"
                ):
                    raise ValueError()
            except (Exception, KeyboardInterrupt):
                print(
                    "TLS was authorized. Renewal was not confirmed. Check kms-renewal-status before retrying.",
                    file=sys.stderr,
                )
                raise
            print(
                "PASS: twice-daily certificate checks armed for this TLS instance.",
                flush=True,
            )
        print(
            "PASS: verified public certificate saved. Wrapped identity unchanged.",
            flush=True,
        )
        return
    print("Touch the YubiKey to wrap and verify the updated state.", flush=True)
    encoded = crypt(wrap, result, wrap=True, environment=environment)
    print("Touch the YubiKey to verify independent state recovery.", flush=True)
    recovered = crypt(unwrap, encoded, wrap=False, environment=environment)
    if not hmac.compare_digest(result, recovered):
        raise ValueError("State verification failed")
    publish_remote(
        encoded,
        previous,
        environment=environment,
        saved=saved,
        fullchain=identity(result)[1] if environment == "production" else None,
    )
    print(
        "PASS: verified ciphertext stored on the coordinator; previous ciphertext archived there when present.",
        flush=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("recover", "init", "recreate", "import"), default="recover"
    )
    parser.add_argument(
        "--import-record",
        type=Path,
        default=os.environ.get("ACME_IMPORT_RECORD") or None,
    )
    parser.add_argument(
        "--environment", choices=("staging", "production"), default="staging"
    )
    parser.add_argument("--activate-tls", action="store_true")
    parser.add_argument("--email", required=True)
    parser.add_argument("--wrap", type=Path, required=True)
    parser.add_argument("--unwrap", type=Path, required=True)
    args = parser.parse_args()
    if args.activate_tls and (
        args.environment != "production" or args.mode != "recover"
    ):
        parser.error("TLS activation requires production recovery")
    if (args.mode == "import") != (args.import_record is not None):
        parser.error("Only import mode requires --import-record")
    if len(args.email) > 254 or not EMAIL.fullmatch(args.email):
        parser.error("Supply one public ACME email")
    try:
        secrets.harden()
        os.umask(0o077)
        operate(
            args.mode,
            args.email,
            secrets.executable(args.wrap),
            secrets.executable(args.unwrap),
            args.import_record,
            environment=args.environment,
            authorize_tls=args.activate_tls,
        )
    except (Exception, KeyboardInterrupt):
        print(
            "ACME state operation failed; private details suppressed. Existing state is not implicitly recreated. Inspect the record/archive before retrying.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
