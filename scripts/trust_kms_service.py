"""Run the locked Trust KMS service with explicit TLS authorization."""

import argparse
import json
import os
import signal
import socket
import sys
import threading
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parent))

from homelab.trust_kms import control, daemon, envelope, registration, session, tls  # noqa: E402

DEFAULT_SOCKET = Path("/run/trust-kms/control.sock")


def serve_locked(
    path: Path,
    *,
    tls_path: Path | None = None,
    address: str = tls.ADDRESS,
    ca_file: Path = tls.CA_FILE,
) -> None:
    tls.harden_process()
    stop = threading.Event()

    def request_stop(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    authority = daemon.Authority(
        {
            registration.NODE: session.Policy(
                frozenset({registration.KEY_ID}), registration.KEY_ID
            )
        }
    )
    listener = tls.Listener(authority, address=address, ca_file=ca_file)
    with (
        authority.run(),
        control.listen(authority, path, allowed_uids={0, os.geteuid()}),
        control.listen(
            authority,
            path.with_name("tls.sock") if tls_path is None else tls_path,
            allowed_uids={0, os.geteuid()},
            handler=listener.dispatch,
            frame_limit=tls.FRAME_LIMIT,
        ),
    ):
        try:
            while not stop.wait(0.25):
                listener.expire()
                if listener.expired.is_set():
                    # End the instance and its bound renewal workspace.
                    # Restart=on-failure brings up a fresh locked daemon.
                    raise ValueError("TLS authorization expired")
        finally:
            listener.close()


def request(
    path: Path, action: str, *, timeout: float = control.READ_TIMEOUT, **fields: object
) -> dict[str, object]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(control.READ_TIMEOUT)
        peer.connect(str(path))
        control.send(peer, {"protocol": control.PROTOCOL, "action": action, **fields})
        return control.receive(peer, timeout=timeout)


def node_window(path: Path, action: str) -> None:
    if os.geteuid() != 0:
        raise ValueError("KMS control requires root")
    tls.harden_process()
    if action == "node-open":
        tls.require_memory_policy()
        raw = sys.stdin.buffer.read(1025)
        if len(raw) > 1024:
            raise ValueError("Oversized request")
        data: object = json.loads(raw, object_pairs_hook=envelope.unique)
        if not isinstance(data, dict) or data.keys() != {
            "instance",
            "request_id",
            "key",
        }:
            raise ValueError("Unexpected request")
        payload = cast(dict[str, object], data)
        status = tls.local("status", socket_path=path.with_name("tls.sock"))
        instance = envelope.node_uuid(payload["instance"])
        if status.get("instance") != instance or status.get("tls_state") != "active":
            raise ValueError("TLS is not active on the expected instance")
        key = payload["key"]
        if not isinstance(key, str):
            raise ValueError("Invalid key")
        envelope.decode(key, 32)
        result = request(
            path,
            "open-boot-window",
            timeout=10,
            expected_instance=instance,
            request_id=envelope.node_uuid(payload["request_id"]),
            grants=[
                {
                    "node_uuid": registration.NODE,
                    "key_id": registration.KEY_ID,
                    "key": key,
                }
            ],
        )
        if result.get("state") != "active" or result.get("authorized") != [
            [registration.NODE, registration.KEY_ID]
        ]:
            raise ValueError("Activation was not confirmed")
    else:
        result = request(
            path, "lock-KMS" if action == "node-lock" else "status", timeout=10
        )
        if action == "node-lock" and (
            result.get("state") != "locked" or result.get("authorized") != []
        ):
            raise ValueError("Lock was not confirmed")
    if result.get("error") is not None:
        raise ValueError("KMS request failed")
    fields = ("instance", "state", "request_id", "remaining", "authorized")
    print(json.dumps({field: result[field] for field in fields}))


def check_locked(path: Path) -> None:
    status = request(path, "status")
    if (
        status.get("protocol") != control.PROTOCOL
        or status.get("state") != "locked"
        or status.get("authorized") != []
        or status.get("remaining") != 0
    ):
        raise ValueError("KMS did not report a clean locked startup")
    # Print only known public fields, even if the peer sends unexpected keys.
    instance = envelope.node_uuid(status.get("instance"))
    tls_status = tls.local("status", socket_path=path.with_name("tls.sock"))
    if (
        tls_status.get("instance") != instance
        or tls_status.get("kms_state") != "locked"
        or tls_status.get("tls_state") not in ("disabled", "active")
    ):
        raise ValueError("TLS status does not match locked KMS instance")
    print(
        json.dumps(
            {
                "state": "locked",
                "instance": instance,
                "listener": tls_status["tls_state"],
            }
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "serve-locked",
            "status",
            "node-open",
            "node-lock",
            "node-status",
        ),
    )
    parser.add_argument("--socket", type=Path, default=DEFAULT_SOCKET)
    args = parser.parse_args()
    path: Path = args.socket
    try:
        if args.action == "serve-locked":
            serve_locked(path)
        elif args.action == "status":
            check_locked(path)
        else:
            node_window(path, args.action)
    except (OSError, ValueError):
        print("Trust KMS command failed. Check service state.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
