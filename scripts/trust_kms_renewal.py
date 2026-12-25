"""Manage the production renewal inputs and reconcile the live TLS certificate."""

import base64
import fcntl
import json
import os
import resource
import socket
import ssl
import stat
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import cast
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, "/usr/local/lib/trust-kms")

import trust_kms_acme_certbot as acme  # noqa: E402
import trust_kms_acme_record as records  # noqa: E402
from trust_kms_acme_profile import EMAIL, TOKEN, profile  # noqa: E402
from trust_kms_acme_state import LIMIT  # noqa: E402
from trust_kms_tls_payload import identity  # noqa: E402

ROOT = Path("/run/trustkmsrenew")
MOUNT = "run-trustkmsrenew.mount"
TIMER = "trust-kms-renew.timer"
SERVICE = "trust-kms-renew.service"
CREDENTIALS = "credentials.json"
CHECK = "last-check.json"
LOCK = Path("/run/trust-kms-renew.lock")


def systemctl(*args: str) -> str:
    return subprocess.run(
        ["/usr/bin/systemctl", *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        timeout=40,
    ).stdout.strip()


def listener(action: str, **fields: object) -> dict[str, object]:
    from homelab.trust_kms import tls

    return tls.local(action, socket_path=tls.SOCKET, **fields)


def active(instance: str) -> str:
    status = listener("status")
    fingerprint = status.get("fingerprint")
    if (
        status.get("instance") != instance
        or status.get("tls_state") != "active"
        or not isinstance(fingerprint, str)
    ):
        raise ValueError("TLS authorization ended")
    return fingerprint


def selected(expected: str, *, recover: bool = False) -> bytes:
    action = "recover-current" if recover else "get-current"
    request = expected.encode() if recover else b""
    current = json.loads(records.access(action, request, environment="production"))
    if records.digest(base64.b64decode(current["record"], validate=True)) != expected:
        raise ValueError("Production identity changed")
    return base64.b64decode(current["fullchain"], validate=True)


def fingerprint(leaf: x509.Certificate) -> str:
    return leaf.fingerprint(hashes.SHA256()).hex()


def served() -> str:
    from homelab.trust_kms import tls

    host, port = tls.ADDRESS.split(":")
    context = ssl.create_default_context(cafile=str(acme.CA_FILE))
    context.set_alpn_protocols(["h2"])
    with socket.create_connection((host, int(port)), timeout=10) as raw:
        with context.wrap_socket(raw, server_hostname=acme.HOSTNAME) as peer:
            der = peer.getpeercert(binary_form=True)
            if not der or peer.selected_alpn_protocol() != "h2":
                raise ValueError()
            return fingerprint(x509.load_der_x509_certificate(der))


def reconcile(instance: str, chain: bytes) -> None:
    target = fingerprint(acme.verify_chain(chain))
    current = active(instance)
    if current != target:
        result = listener(
            "reload-tls",
            expected_instance=instance,
            expected_fingerprint=current,
            certificate=base64.b64encode(chain).decode(),
        )
        if result.get("error") is not None or active(instance) != target:
            raise ValueError("Certificate reload failed")
        print(
            "Reloaded saved certificate on the authorized listener.",
            file=sys.stderr,
            flush=True,
        )
    if served() != target:
        raise ValueError("TLS handshake did not return the saved certificate")


@contextmanager
def workspace() -> Generator[int]:
    fd = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (
            info.st_uid != 0
            or stat.S_IMODE(info.st_mode) != 0o700
            or not ROOT.is_mount()
        ):
            raise ValueError()
        acme.require_noswap_mount(fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def generation() -> str:
    # A stop also cancels workstation requests still waiting for a YubiKey or SSH.
    try:
        return LOCK.with_suffix(".generation").read_text()
    except FileNotFoundError:
        return "initial"


def inputs(raw: bytes) -> dict[str, str]:
    if len(raw) > 2 * LIMIT:
        raise ValueError()
    data: dict[str, object] = json.loads(raw)
    if data.keys() != {
        "instance",
        "record",
        "state",
        "email",
        "token",
        "generation",
    } or not all(isinstance(value, str) for value in data.values()):
        raise ValueError()
    checked = cast(dict[str, str], data)
    if (
        len(checked["email"]) > 254
        or not EMAIL.fullmatch(checked["email"])
        or not TOKEN.fullmatch(base64.b64decode(checked["token"], validate=True))
    ):
        raise ValueError()
    seed = base64.b64decode(checked["state"], validate=True)
    if len(seed) > LIMIT or json.loads(seed)["format"] != profile("production").format:
        raise ValueError()
    return checked


def activate(data: dict[str, str], chain: bytes) -> None:
    """Activate only after the timer and its inputs are in place."""
    instance = data["instance"]
    key, original = identity(base64.b64decode(data["state"], validate=True))
    target = fingerprint(acme.check_successor(original, chain))
    current = listener("status")
    if current.get("instance") != instance or current.get("kms_state") != "locked":
        raise ValueError("Listener changed during authorization")
    if current.get("tls_state") == "active":
        # Repair a stopped or incomplete enrollment without restarting TLS.
        # The listener accepts a changed chain only for its existing key.
        reconcile(instance, chain)
        return
    if current.get("tls_state") != "disabled":
        raise ValueError()
    try:
        result = listener(
            "authorize-tls",
            expected_instance=instance,
            private_key=base64.b64encode(key).decode(),
            certificate=base64.b64encode(chain).decode(),
        )
    except Exception:
        # The listener may have activated before its reply was lost.
        if active(instance) == target:
            return
        raise
    if (
        result.get("instance") != instance
        or result.get("kms_state") != "locked"
        or result.get("tls_state") != "active"
        or result.get("fingerprint") != target
    ):
        raise ValueError("TLS activation failed")


def publish_workspace_file(directory: int, name: str, raw: bytes) -> None:
    # Keep incomplete files invisible and always write to the original mount.
    fd = os.open(".", os.O_TMPFILE | os.O_WRONLY, 0o600, dir_fd=directory)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.link(f"/proc/self/fd/{fd}", name, dst_dir_fd=directory)


def arm(raw: bytes) -> None:
    # Stop waits for an enrollment that already owns this lock. A delayed
    # request that arrives later must still match the preflight generation.
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data = inputs(raw)
        if data["generation"] != generation():
            raise ValueError("Renewal authorization was cancelled")
        chain = selected(data["record"])
        acme.verify_chain(chain)
        if ROOT.is_mount():
            raise ValueError("Renewal workspace already exists")
        # BindsTo propagates a listener restart as a restart transaction.
        # Let the mount start only during explicit authorization.
        marker = LOCK.with_suffix(".arm")
        marker.touch(mode=0o600)
        try:
            systemctl("start", MOUNT)
        finally:
            marker.unlink(missing_ok=True)
        try:
            with workspace() as directory:
                publish_workspace_file(directory, CREDENTIALS, raw)
                systemctl("start", TIMER)
                if systemctl("is-active", TIMER) != "active":
                    raise ValueError("Renewal timer failed to start")
                activate(data, chain)
        except BaseException:
            systemctl("stop", MOUNT)
            raise


def stop() -> None:
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        systemctl("stop", TIMER, SERVICE, MOUNT)
        if ROOT.is_mount():
            raise ValueError()
        LOCK.with_suffix(".generation").write_text(uuid4().hex)


def publish_renewal(instance: str, record: str, saved: bytes, candidate: bytes) -> None:
    pending = records.pending_path(record, saved)
    fallback = ROOT / pending.name
    # Stage a verified public chain before taking the storage lock. A busy
    # reader or interrupted replacement then leaves a recoverable result.
    try:
        records.save_chain(pending, candidate, saved)
    except OSError:
        # A full or read-only SD card need not force another ACME order.
        records.save_chain(fallback, candidate, saved)
        raise
    fallback.unlink(missing_ok=True)
    active(instance)
    if selected(record, recover=True) != candidate:
        raise ValueError("Selected certificate changed")
    print("Saved renewed public certificate. Checking listener reload.", flush=True)
    reconcile(instance, candidate)


def renew(data: dict[str, str]) -> str:
    instance, record = data["instance"], data["record"]
    saved = selected(record)
    pending = records.pending_path(record, saved)
    if pending.exists():
        active(instance)
        recovered = selected(record, recover=True)
        if recovered != saved:
            reconcile(instance, recovered)
            return "publication-retry"
    fallback = records.current_bytes(ROOT / pending.name, acme.CHAIN_LIMIT)
    if fallback is not None:
        active(instance)
        publish_renewal(instance, record, saved, fallback)
        return "publication-retry"
    # A previous deploy may have reached disk but not the listener.
    reconcile(instance, saved)
    request = {key: data[key] for key in ("state", "token", "email")}
    request["mode"] = acme.renewal_mode()
    request["fullchain"] = base64.b64encode(saved).decode()
    print(
        "Production renewal paused for staging. Verifying the existing certificate only."
        if acme.PRODUCTION_RENEWAL_PAUSED
        else "Checking production certificate with Certbot.",
        flush=True,
    )
    candidate = subprocess.run(
        ["/usr/local/sbin/trust-kms-acme-state", "production", "scheduled"],
        input=json.dumps(request).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=240,
    ).stdout
    acme.check_successor(saved, candidate)
    if candidate == saved:
        active(instance)
        if selected(record) != saved:
            raise ValueError("Selected certificate changed")
        print("Verified existing production certificate.", flush=True)
    else:
        publish_renewal(instance, record, saved, candidate)
    return request["mode"]


def read_check() -> dict[str, str] | None:
    try:
        raw = records.current_bytes(ROOT / CHECK, 4096)
        if not raw:
            return None
        check: dict[str, object] = json.loads(raw)
        if (
            type(check) is dict
            and set(check) == {"instance", "record", "generation", "mode"}
            and all(isinstance(value, str) and value for value in check.values())
            and check["mode"] in ("certbot", "verify-only", "publication-retry")
            and check["generation"] == generation()
        ):
            return cast(dict[str, str], check)
    except (OSError, ValueError, TypeError):
        pass
    return None


def status() -> dict[str, object]:
    def field(unit: str, name: str) -> str:
        return systemctl("show", unit, "--property", name, "--value")

    last = field(SERVICE, "ExecMainStartTimestamp")
    check = read_check()
    return {
        "generation": generation(),
        "production_renewal_paused": acme.PRODUCTION_RENEWAL_PAUSED,
        "mounted": ROOT.is_mount(),
        "credentials": (ROOT / CREDENTIALS).is_file(),
        "timer": field(TIMER, "ActiveState"),
        "next_check": field(TIMER, "NextElapseUSecRealtime") or None,
        "job": field(SERVICE, "ActiveState"),
        "last_started": last or None,
        "last_check_mode": check["mode"] if check else None,
        "result": field(SERVICE, "Result") if last else None,
    }


def run_check(directory: int) -> None:
    # A failed or interrupted run must not inherit the previous success.
    try:
        os.unlink(CHECK, dir_fd=directory)
    except FileNotFoundError:
        pass
    fd = os.open(CREDENTIALS, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        data = inputs(stream.read(2 * LIMIT + 1))
    result = {key: data[key] for key in ("instance", "record", "generation")}
    result["mode"] = renew(data)
    publish_workspace_file(directory, CHECK, json.dumps(result).encode())


def smoke() -> None:
    report = status()
    check = read_check()
    if (
        check is None
        or check["mode"] != acme.renewal_mode()
        or not report["mounted"]
        or not report["credentials"]
        or report["timer"] != "active"
        or not report["next_check"]
        or report["job"] != "inactive"
        or report["result"] != "success"
    ):
        raise ValueError()
    chain = records.access(
        "observe-chain", check["record"].encode(), environment="production"
    )
    target = fingerprint(acme.verify_chain(chain))
    if (
        active(check["instance"]) != target
        or served() != target
        or read_check() != check
    ):
        raise ValueError()
    print("PASS: authorized renewal timer, last check and served certificate verified.")
    if acme.PRODUCTION_RENEWAL_PAUSED:
        print("Production renewal remains paused for staging.")


def main() -> int:
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.umask(0o077)
        if os.geteuid() != 0:
            raise ValueError()
        if sys.argv[1:] == ["status"]:
            print(json.dumps(status()))
        elif sys.argv[1:] == ["stop"]:
            stop()
        elif sys.argv[1:] == ["authorize"]:
            acme.require_coordinator_hardening()
            from homelab.trust_kms import tls

            tls.harden_process()
            arm(sys.stdin.buffer.read(2 * LIMIT + 1))
            print("ok")
        elif sys.argv[1:] == ["smoke"]:
            smoke()
        elif sys.argv[1:] == ["run"]:
            acme.require_coordinator_hardening()
            with workspace() as directory:
                run_check(directory)
        else:
            raise ValueError()
    except Exception:
        print(
            "Trust KMS renewal operation failed. Inspect renewal, saved and served status.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
