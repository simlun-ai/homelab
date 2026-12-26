"""Coordinator-local storage for wrapped identities and public production chains."""

import base64
import fcntl
import hashlib
import json
import os
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives import hashes

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust_kms_acme_certbot as acme  # noqa: E402
from trust_kms_acme_profile import profile  # noqa: E402

LIMIT = 1024 * 1024
KEY_ID = profile("staging").key_id
STORE = profile("staging").directory
FILENAME = profile("staging").filename


def current_bytes(record: Path, limit: int = 2 * LIMIT) -> bytes | None:
    if not os.path.lexists(record):
        return None
    if not stat.S_ISREG(record.lstat().st_mode):
        raise ValueError("Expected regular wrapped record")
    with record.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Oversized state file")
    return data


def publish(record: Path, candidate: Path, previous: bytes | None) -> None:
    """Archive first; atomic replacement leaves the previous record on failure."""
    if current_bytes(record) != previous:
        raise ValueError("Record changed during operation")
    if previous is not None:
        archive = record.parent / "archive"
        if archive.is_symlink():
            raise ValueError("Unexpected archive link")
        archive.mkdir(mode=0o700, exist_ok=True)
        destination = archive / f"{record.stem}-{uuid4().hex}.json"
        with destination.open("xb") as stream:
            stream.write(previous)
            stream.flush()
            os.fsync(stream.fileno())
        fd = os.open(archive, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    replace_file(record, candidate)


def replace_file(record: Path, candidate: Path) -> None:
    with candidate.open("rb") as stream:
        os.fsync(stream.fileno())
    os.replace(candidate, record)
    fd = os.open(record.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def digest(data: bytes | None) -> str | None:
    return None if data is None else hashlib.sha256(data).hexdigest()


def validate_record(data: bytes, *, environment: str = "staging") -> None:
    # Structural/context guard only. AEAD and plaintext verification are performed
    # by the workstation with the YubiKey before publication, never on the Pi.
    if not data or len(data) > 2 * LIMIT:
        raise ValueError("Invalid record size")
    value = json.loads(data)
    if set(value) != {
        "format",
        "root_key",
        "key_id",
        "revision",
        "salt",
        "nonce",
        "ciphertext",
    }:
        raise ValueError("Invalid record fields")
    if (
        value["format"] != "homelab-wrap-v1"
        or value["key_id"] != profile(environment).key_id
        or value["root_key"] != "golden-1"
    ):
        raise ValueError("Unexpected record context")
    if (
        type(value["revision"]) is not int
        or not 1 <= value["revision"] <= 9007199254740991
    ):
        raise ValueError("Invalid revision")
    for field, minimum, maximum in (
        ("salt", 32, 32),
        ("nonce", 12, 12),
        ("ciphertext", 16, LIMIT + 16),
    ):
        raw = base64.b64decode(value[field], validate=True)
        if not minimum <= len(raw) <= maximum:
            raise ValueError("Invalid encoded field")


def chain_path(record: Path, wrapped: bytes) -> Path:
    # A recreated identity selects a different chain even after a power failure.
    return record.parent / f"fullchain-{digest(wrapped)}.pem"


def pending_path(identity: str, saved: bytes) -> Path:
    # Bind an uncommitted renewal to both inputs of the compare-and-replace.
    pair = hashlib.sha256(identity.encode() + b":" + saved).hexdigest()
    return profile("production").directory / f"renewed-{pair}.pem"


def promote_pending(record: Path, wrapped: bytes, saved: bytes) -> bytes:
    """Finish an interrupted scheduled publication under the storage lock."""
    pending = pending_path(hashlib.sha256(wrapped).hexdigest(), saved)
    candidate = current_bytes(pending, acme.CHAIN_LIMIT)
    if candidate is None:
        return saved
    validate_record(wrapped, environment="production")
    leaf = acme.check_successor(saved, candidate)
    if leaf.not_valid_after_utc <= datetime.now(UTC):
        # Expired input must still be recoverable through the workstation.
        return saved
    acme.verify_chain(candidate)
    replace_file(chain_path(record, wrapped), pending)
    return candidate


def save_chain(path: Path, data: bytes, previous: bytes | None) -> None:
    # The writer checks exactly what can reach disk, even for direct invocations.
    acme.verify_chain(data)
    if previous is not None:
        acme.check_successor(previous, data)
        if previous == data:
            return
    candidate = path.parent / f".pending-{uuid4().hex}.pem"
    try:
        with candidate.open("xb") as stream:
            stream.write(data)
        replace_file(path, candidate)
    finally:
        candidate.unlink(missing_ok=True)


def chain_status(saved: bytes | None) -> bytes:
    leaf = None if saved is None else acme.public_leaf(saved)
    result = {
        "saved_fingerprint": leaf.fingerprint(hashes.SHA256()).hex() if leaf else None,
        "saved_cert_not_before": leaf.not_valid_before_utc.isoformat()
        if leaf
        else None,
        "saved_cert_not_after": leaf.not_valid_after_utc.isoformat() if leaf else None,
    }
    return json.dumps(result).encode() + b"\n"


def access(action: str, request: bytes, *, environment: str = "staging") -> bytes:
    production = environment == "production"
    if not production and action not in ("get", "put"):
        raise ValueError("Invalid staging operation")
    selected = profile(environment)
    directory = STORE if environment == "staging" else selected.directory
    record = directory / selected.filename
    # The tools play provisions this directory; never follow a substituted link.
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("Unexpected record directory permissions")
        # A smoke probe must never take the writer's nonblocking lock.
        # Both published files are replaced atomically. Check the selected
        # identity again after reading its public chain to catch recreation.
        if production and action == "observe-chain":
            wrapped = current_bytes(record)
            if wrapped is None or digest(wrapped) != request.decode():
                raise ValueError("Production identity changed")
            chain = current_bytes(chain_path(record, wrapped), acme.CHAIN_LIMIT)
            if chain is None or current_bytes(record) != wrapped:
                raise ValueError("No matching public chain")
            return chain
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = current_bytes(record)
        saved = None
        if production and previous is not None:
            saved = current_bytes(chain_path(record, previous), acme.CHAIN_LIMIT)
        if production and action == "status":
            return chain_status(saved)
        if production and action == "recover-current":
            if request and request.decode() != digest(previous):
                raise ValueError("Production identity changed")
            if previous is not None and saved is not None:
                saved = promote_pending(record, previous, saved)
            action = "get-current"
        # Require upgraded clients on both ends before production recovery.
        if action == ("get-current" if production else "get"):
            result = {
                "record": None
                if previous is None
                else base64.b64encode(previous).decode()
            }
            if production:
                if saved is not None:
                    acme.public_leaf(saved)
                result["fullchain"] = (
                    None if saved is None else base64.b64encode(saved).decode()
                )
            return json.dumps(result).encode()
        if len(request) > 3 * LIMIT or action not in ("put", "save-chain"):
            raise ValueError("Invalid record operation")
        message = json.loads(request)
        if message["expected"] != digest(previous):
            raise ValueError("State changed; retry from recovery")
        if production and message["expected_chain"] != digest(saved):
            raise ValueError("Certificate changed; retry from recovery")
        if action == "save-chain":
            if previous is None:
                raise ValueError("Missing wrapped identity")
            validate_record(previous, environment=environment)
            fullchain = base64.b64decode(message["fullchain"], validate=True)
            save_chain(chain_path(record, previous), fullchain, saved)
            return b"ok\n"
        replacement = base64.b64decode(message["record"], validate=True)
        validate_record(replacement, environment=environment)
        if production:
            # Write the public file before committing the new identity. A failed
            # identity publication leaves the previous pair selected.
            if replacement == previous:
                raise ValueError("Use save-chain for the current identity")
            fullchain = base64.b64decode(message["fullchain"], validate=True)
            save_chain(chain_path(record, replacement), fullchain, None)
        candidate = directory / f".pending-{uuid4().hex}.json"
        try:
            with candidate.open("xb") as stream:
                stream.write(replacement)
            publish(record, candidate, previous)
        finally:
            candidate.unlink(missing_ok=True)
        return b"ok\n"
    finally:
        os.close(fd)


def main() -> int:
    try:
        os.umask(0o077)
        if len(sys.argv) not in (2, 3) or sys.argv[1] not in (
            "get",
            "get-current",
            "recover-current",
            "put",
            "save-chain",
            "status",
        ):
            raise ValueError()
        environment = sys.argv[2] if len(sys.argv) == 3 else "staging"
        profile(environment)
        request = (
            b""
            if sys.argv[1] in ("get", "get-current", "recover-current", "status")
            else sys.stdin.buffer.read(3 * LIMIT + 1)
        )
        sys.stdout.buffer.write(access(sys.argv[1], request, environment=environment))
        sys.stdout.buffer.flush()
    except Exception:
        print(
            "Coordinator ACME storage operation failed; current state may have changed. Inspect before retrying.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
