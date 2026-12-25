"""Bounded Talos KMS RPC adapter for the coordinator and loopback rehearsal."""

from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

import grpc
from google.protobuf.message import DecodeError

from homelab.talos_kms_wire import MAX_MESSAGE_BYTES as MAX_MESSAGE_BYTES
from homelab.talos_kms_wire import REQUEST as REQUEST
from homelab.talos_kms_wire import RESPONSE as RESPONSE
from homelab.talos_kms_wire import SERVICE as SERVICE

from . import envelope, session, worker


class _Authority(Protocol):
    def status(self) -> session.Status: ...
    def seal(self, node: str, data: bytes, /) -> bytes: ...
    def unseal(self, node: str, data: bytes, /) -> bytes: ...
    def lock(self) -> None: ...
    def release(self, epoch: str | None, data: bytes) -> bytes: ...


@dataclass(frozen=True, repr=False)
class _Reply:
    epoch: str | None
    data: bytes


def _handler(
    authority: _Authority, operation: Callable[[str, bytes], bytes]
) -> Callable[[bytes, grpc.ServicerContext], _Reply]:
    def handle(raw: bytes, context: grpc.ServicerContext) -> _Reply:
        try:
            before = authority.status()
            if before.state != "active":
                raise session.Locked()
            message = REQUEST.FromString(raw)
            result = operation(message.node_uuid, message.data)
            response = RESPONSE()
            response.data = result
            encoded = response.SerializeToString()
            after = authority.status()
            if after.state != "active" or before.session_id != after.session_id:
                raise session.Locked()
        except session.Locked:
            context.abort(grpc.StatusCode.FAILED_PRECONDITION, "KMS locked")
        except session.Denied:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "KMS request denied")
        except session.Capacity:
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "KMS capacity exhausted")
        except worker.Unavailable:
            context.abort(grpc.StatusCode.UNAVAILABLE, "KMS worker unavailable")
        except (DecodeError, envelope.InvalidArgument):
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid KMS request")
        except Exception:
            context.abort(grpc.StatusCode.INTERNAL, "KMS request failed")

        if not context.is_active():
            context.abort(grpc.StatusCode.CANCELLED, "KMS request cancelled")
        return _Reply(before.session_id, encoded)

    return handle


class ServerIdentity:
    """Supply verified certificate changes to gRPC without stopping the server."""

    def __init__(self, key: bytes, chain: bytes) -> None:
        self.key = key
        self._lock = Lock()
        self._configuration = self._build(chain)

    def _build(self, chain: bytes) -> grpc.ServerCertificateConfiguration:
        # Debian's gRPC 1.51.1 asserts pem_root_certs is non-null even with
        # client authentication disabled. Supply the verified public chain.
        return grpc.ssl_server_certificate_configuration(
            [(self.key, chain)], root_certificates=chain
        )

    def configuration(self) -> grpc.ServerCertificateConfiguration:
        # gRPC calls this during handshakes. Never wait for the listener's
        # control lock here, since server shutdown waits for gRPC.
        with self._lock:
            return self._configuration

    def replace_chain(self, chain: bytes) -> None:
        candidate = self._build(chain)
        with self._lock:
            self._configuration = candidate


@contextmanager
def listen_tls(
    authority: _Authority, *, identity: ServerIdentity, address: str
) -> Generator[str]:
    """Bind only the caller-selected address, using in-memory TLS material."""
    with ThreadPoolExecutor(max_workers=session.MAX_INFLIGHT) as executor:
        server = grpc.server(
            executor,
            options=(
                ("grpc.max_receive_message_length", MAX_MESSAGE_BYTES),
                ("grpc.max_send_message_length", MAX_MESSAGE_BYTES),
                ("grpc.so_reuseport", 0),
            ),
            maximum_concurrent_rpcs=session.MAX_INFLIGHT,
        )

        def serialize(reply: _Reply) -> bytes:
            return authority.release(reply.epoch, reply.data)

        server.add_generic_rpc_handlers(
            (
                grpc.method_handlers_generic_handler(
                    SERVICE,
                    {
                        "Seal": grpc.unary_unary_rpc_method_handler(
                            _handler(authority, authority.seal),
                            response_serializer=serialize,
                        ),
                        "Unseal": grpc.unary_unary_rpc_method_handler(
                            _handler(authority, authority.unseal),
                            response_serializer=serialize,
                        ),
                    },
                ),
            )
        )
        try:
            credentials = grpc.dynamic_ssl_server_credentials(
                identity.configuration(),
                identity.configuration,
                require_client_authentication=False,
            )
            port = server.add_secure_port(address, credentials)
            if port == 0:
                raise ValueError("TLS bind failed")
            server.start()
            yield address.rsplit(":", 1)[0] + f":{port}"
        finally:
            try:
                authority.lock()
            finally:
                server.stop(0).wait()


@contextmanager
def listen_loopback(
    authority: _Authority, *, private_key: bytes, certificate: bytes
) -> Generator[str]:
    with listen_tls(
        authority,
        identity=ServerIdentity(private_key, certificate),
        address="127.0.0.1:0",
    ) as endpoint:
        yield endpoint
