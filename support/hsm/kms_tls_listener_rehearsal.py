"""TLS identity, locked listener and operator-delivery regression checks."""

from __future__ import annotations

import base64
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import grpc
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import trust_kms_acme_state_operator as operator  # noqa: E402
import trust_kms_renewal as renewal  # noqa: E402
import trust_kms_tls_payload as extraction  # noqa: E402
from homelab.trust_kms import control, daemon, session, tls, transport  # noqa: E402
from rehearsal_swap import mock_swap_if_active  # noqa: E402


def identity(hostname: str = tls.HOSTNAME) -> tuple[bytes, bytes]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(minutes=10))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(hostname)]), critical=False
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ), cert.public_bytes(serialization.Encoding.PEM)


class IdentityTests(unittest.TestCase):
    def test_in_memory_native_verification_rejects_untrusted_mismatch_and_wrong_name(
        self,
    ) -> None:
        key, cert = identity()
        with tempfile.TemporaryDirectory() as directory:
            ca = Path(directory) / "public-ca.pem"
            ca.write_bytes(cert)
            self.assertEqual(
                tls.verified(key, cert + cert, ca_file=ca).subject,
                x509.load_pem_x509_certificate(cert).subject,
            )
            with self.assertRaises(subprocess.CalledProcessError):
                tls.verified(key, cert + cert)  # Not system trusted.
            other_key, wrong_cert = identity("wrong.example.org")
            for bad_key, chain in (
                (other_key, cert + cert),
                (other_key, wrong_cert + wrong_cert),
            ):
                with self.assertRaises(ValueError):
                    tls.verified(bad_key, chain, ca_file=ca)

    def test_snapshot_extraction_is_memory_only_and_rejects_cross_environment_and_escapes(
        self,
    ) -> None:
        key, cert = identity()
        directory = "live/" + tls.HOSTNAME + "/"
        entries = {
            directory + "privkey.pem": {"link": "../../archive/key.pem"},
            "archive/key.pem": {"data": base64.b64encode(key).decode()},
            directory + "fullchain.pem": {"data": base64.b64encode(cert).decode()},
            "accounts/private_key.json": {
                "data": base64.b64encode(b"account-must-not-be-delivered").decode()
            },
        }
        value = {"format": "trust-acme-production-v1", "entries": entries}
        result = extraction.payload(json.dumps(value).encode(), "instance")
        self.assertNotIn(b"account-must-not-be-delivered", result)
        decoded = json.loads(result)
        self.assertEqual(
            set(decoded), {"expected_instance", "private_key", "certificate"}
        )
        self.assertEqual(base64.b64decode(decoded["private_key"]), key)
        self.assertEqual(base64.b64decode(decoded["certificate"]), cert)
        value["format"] = "trust-acme-staging-v1"
        with self.assertRaises(ValueError):
            extraction.payload(json.dumps(value).encode(), "instance")
        value["format"] = "trust-acme-production-v1"
        entries[directory + "privkey.pem"] = {"link": "../../../escape"}
        with self.assertRaises(ValueError):
            extraction.payload(json.dumps(value).encode(), "instance")


class ListenerTests(unittest.TestCase):
    def test_dynamic_configuration_supplies_roots_for_debian_grpc(self) -> None:
        # gRPC 1.51.1 aborts the process if either configuration omits them.
        key, chain = identity()
        with patch.object(
            grpc,
            "ssl_server_certificate_configuration",
            wraps=grpc.ssl_server_certificate_configuration,
        ) as build:
            server = transport.ServerIdentity(key, chain)
            server.replace_chain(chain)
        self.assertEqual(build.call_count, 2)
        for invocation in build.call_args_list:
            self.assertTrue(invocation.kwargs.get("root_certificates"))

    def test_real_locked_rpc_expiry_and_fresh_instance_rejects_old_authorization(
        self,
    ) -> None:
        key, cert = identity()
        with tempfile.TemporaryDirectory() as directory:
            ca = Path(directory) / "ca.pem"
            ca.write_bytes(cert)
            authority = daemon.Authority({})
            listener = tls.Listener(authority, address="127.0.0.1:0", ca_file=ca)
            self.assertEqual(listener.status()["tls_state"], "disabled")
            message: dict[str, object] = {
                "protocol": 1,
                "action": "authorize-tls",
                "expected_instance": authority.status().instance,
                "private_key": base64.b64encode(key).decode(),
                "certificate": base64.b64encode(cert + cert).decode(),
            }
            try:
                with patch.object(tls, "require_memory_policy"):
                    status = listener.dispatch(message)
                self.assertEqual(status["kms_state"], "locked")
                self.assertEqual(status["tls_state"], "active")
                endpoint = status["endpoint"]
                assert isinstance(endpoint, str)
                with grpc.secure_channel(
                    endpoint,
                    grpc.ssl_channel_credentials(cert),
                    options=(("grpc.ssl_target_name_override", tls.HOSTNAME),),
                ) as channel:
                    grpc.channel_ready_future(channel).result(timeout=5)
                    for method in ("Seal", "Unseal"):
                        rpc: grpc.UnaryUnaryMultiCallable[bytes, bytes] = (
                            channel.unary_unary(f"/{transport.SERVICE}/{method}")
                        )
                        with self.assertRaises(grpc.RpcError) as caught:
                            rpc(b"public-test", timeout=5)
                        self.assertEqual(
                            caught.exception.code(), grpc.StatusCode.FAILED_PRECONDITION
                        )
                with self.assertRaises(session.Locked):
                    listener.dispatch(message)
                future = datetime.now(UTC) + timedelta(days=1)
                with patch.object(tls, "datetime", Mock(now=Mock(return_value=future))):
                    self.assertEqual(listener.status()["tls_state"], "disabled")
                self.assertIsNone(listener.status()["fingerprint"])
                fresh = tls.Listener(
                    daemon.Authority({}), address="127.0.0.1:0", ca_file=ca
                )
                with self.assertRaises(session.Locked):
                    fresh.dispatch(message)
                self.assertEqual(fresh.status()["tls_state"], "disabled")
            finally:
                listener.close()

    def test_reload_on_new_connections_preserves_open_window_and_deadline(self) -> None:
        key = ec.generate_private_key(ec.SECP256R1())
        signer = ec.generate_private_key(ec.SECP256R1())
        current = datetime.now(UTC)
        issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Rehearsal CA")])
        ca_pem = (
            x509.CertificateBuilder()
            .subject_name(issuer)
            .issuer_name(issuer)
            .public_key(signer.public_key())
            .serial_number(1)
            .not_valid_before(current - timedelta(days=1))
            .not_valid_after(current + timedelta(days=90))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(
                x509.KeyUsage(
                    False, False, False, False, False, True, True, False, False
                ),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(signer.public_key()),
                critical=False,
            )
            .sign(signer, hashes.SHA256())
            .public_bytes(serialization.Encoding.PEM)
        )

        def issue(days: int) -> x509.Certificate:
            return (
                x509.CertificateBuilder()
                .subject_name(
                    x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, tls.HOSTNAME)])
                )
                .issuer_name(issuer)
                .public_key(key.public_key())
                .serial_number(days)
                .not_valid_before(current - timedelta(seconds=5))
                .not_valid_after(current + timedelta(days=days))
                .add_extension(
                    x509.AuthorityKeyIdentifier.from_issuer_public_key(
                        signer.public_key()
                    ),
                    critical=False,
                )
                .add_extension(
                    x509.SubjectAlternativeName([x509.DNSName(tls.HOSTNAME)]),
                    critical=False,
                )
                .sign(signer, hashes.SHA256())
            )

        original, renewed = issue(2), issue(30)
        cert = original.public_bytes(serialization.Encoding.PEM)
        ca = Path(self.enterContext(tempfile.TemporaryDirectory())) / "ca.pem"
        ca.write_bytes(ca_pem)
        now = 0.0
        node = str(uuid4())
        key_id = "homelab/v1/trust/kms/disposable/r1"
        authority = daemon.Authority(
            {node: session.Policy(frozenset({key_id}), key_id)}, clock=lambda: now
        )
        self.enterContext(authority.run())
        listener = tls.Listener(authority, address="127.0.0.1:0", ca_file=ca)
        self.addCleanup(listener.close)
        self.enterContext(patch.object(tls, "require_memory_policy"))
        instance = authority.status().instance
        status = listener.dispatch(
            {
                "protocol": 1,
                "action": "authorize-tls",
                "expected_instance": instance,
                "private_key": base64.b64encode(
                    key.private_bytes(
                        serialization.Encoding.PEM,
                        serialization.PrivateFormat.PKCS8,
                        serialization.NoEncryption(),
                    )
                ).decode(),
                "certificate": base64.b64encode(cert + ca_pem).decode(),
            }
        )
        endpoint = str(status["endpoint"])

        def served() -> bytes:
            ctx = ssl.create_default_context(cafile=str(ca))
            ctx.set_alpn_protocols(["h2"])
            with (
                socket.create_connection(
                    ("127.0.0.1", int(endpoint.split(":")[1])), timeout=5
                ) as conn,
                ctx.wrap_socket(conn, server_hostname=tls.HOSTNAME) as peer,
            ):
                return peer.getpeercert(binary_form=True) or b""

        self.assertEqual(served(), original.public_bytes(serialization.Encoding.DER))
        authority.activate(
            instance, str(uuid4()), [session.Grant(node, key_id, b"k" * 32)]
        )
        now += 60
        before = authority.status()
        request: dict[str, object] = {
            "protocol": 1,
            "action": "reload-tls",
            "expected_instance": instance,
            "expected_fingerprint": status["fingerprint"],
            "certificate": base64.b64encode(
                renewed.public_bytes(serialization.Encoding.PEM) + ca_pem
            ).decode(),
        }
        _, other = identity()
        for bad in (
            {"private_key": "unexpected"},
            {"expected_instance": str(uuid4())},
            {"certificate": base64.b64encode(other + other).decode()},
            {"certificate": "!"},
        ):
            with self.assertRaises((ValueError, session.Locked)):
                listener.dispatch({**request, **bad})
        self.assertEqual(served(), original.public_bytes(serialization.Encoding.DER))
        path = ca.parent / "tls.sock"
        with (
            control.listen(
                authority,
                path,
                allowed_uids={os.geteuid()},
                handler=listener.dispatch,
                frame_limit=tls.FRAME_LIMIT,
            ),
            patch.object(tls, "SOCKET", path),
            patch.object(tls, "ADDRESS", endpoint),
            patch.object(renewal.acme, "CA_FILE", ca),
            patch.object(
                renewal.acme,
                "verify_chain",
                side_effect=partial(renewal.acme.verify_chain, ca_file=ca),
            ),
        ):
            chain = renewed.public_bytes(serialization.Encoding.PEM) + ca_pem
            renewal.reconcile(instance, chain)
            renewal.reconcile(instance, chain)
            result = renewal.listener("status")
        self.assertEqual(result["endpoint"], endpoint)
        self.assertEqual(
            result["fingerprint"], renewed.fingerprint(hashes.SHA256()).hex()
        )
        for _ in range(2):
            self.assertEqual(served(), renewed.public_bytes(serialization.Encoding.DER))
        with self.assertRaises(session.Locked):
            listener.dispatch(request)
        with self.assertRaises(ValueError):
            listener.dispatch(
                {
                    **request,
                    "expected_fingerprint": result["fingerprint"],
                    "certificate": base64.b64encode(cert + ca_pem).decode(),
                }
            )
        self.assertEqual(before, authority.status())
        self.assertEqual(before.state, "active")
        now += before.remaining
        self.assertEqual(authority.status().state, "locked")
        self.assertEqual(served(), renewed.public_bytes(serialization.Encoding.DER))

    def test_invalid_identity_does_not_bind(self) -> None:
        authority = daemon.Authority({})
        listener = tls.Listener(authority)
        message: dict[str, object] = {
            "protocol": 1,
            "action": "authorize-tls",
            "expected_instance": authority.status().instance,
            "private_key": base64.b64encode(b"not-a-key").decode(),
            "certificate": base64.b64encode(b"not-a-chain").decode(),
        }
        with (
            mock_swap_if_active("homelab.trust_kms.tls.require_memory_policy"),
            patch.object(transport, "listen_tls") as bind,
            self.assertRaises(ValueError),
        ):
            listener.dispatch(message)
        bind.assert_not_called()
        self.assertEqual(listener.status()["tls_state"], "disabled")

    def test_status_peer_denial_and_actual_socket_delivery(self) -> None:
        authority = daemon.Authority({})
        listener = tls.Listener(authority)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tls.sock"
            with control.listen(
                authority,
                path,
                allowed_uids={os.geteuid()},
                handler=listener.dispatch,
                frame_limit=tls.FRAME_LIMIT,
            ):
                self.assertEqual(
                    tls.local("status", socket_path=path)["tls_state"], "disabled"
                )
            with (
                control.listen(
                    authority,
                    path,
                    allowed_uids=set(),
                    handler=listener.dispatch,
                    frame_limit=tls.FRAME_LIMIT,
                ),
                socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer,
            ):
                # Peer credentials are checked before the server reads a request.
                peer.connect(str(path))
                response = control.receive(peer, frame_limit=tls.FRAME_LIMIT)
                self.assertEqual(response["error"], "PERMISSION_DENIED")


class DeliveryTests(unittest.TestCase):
    def test_repair_unarmed_tls_without_rewrapping_or_separate_activation(self) -> None:
        _, cert = identity()
        chain = cert + cert
        fetched = json.dumps(
            {
                "record": base64.b64encode(b"wrapped").decode(),
                "fullchain": base64.b64encode(chain).decode(),
            }
        ).encode()
        expected: dict[str, object] = {
            "instance": "instance",
            "reload_supported": True,
            "tls_state": "active",
            "kms_state": "locked",
        }
        with (
            patch.object(operator, "tls_status", return_value=expected),
            patch.object(operator, "require_store", return_value=Path("/example")),
            patch.object(
                operator,
                "exchange",
                side_effect=[
                    json.dumps(
                        {
                            "mounted": False,
                            "generation": "before-stop",
                            "timer": "inactive",
                            "production_renewal_paused": operator.acme.PRODUCTION_RENEWAL_PAUSED,
                        }
                    ).encode(),
                    fetched,
                    b"ok\n",
                    b"ok\n",
                ],
            ) as exchange,
            patch.object(operator, "identity", return_value=(b"key", chain)),
            patch.object(operator, "crypt", return_value=b"unchanged") as crypt,
            patch.object(
                operator.secrets, "recover_bundle", return_value=b"public-dummy-token"
            ),
            patch.object(operator, "remote", return_value=chain),
            patch("builtins.print"),
        ):
            operator.operate(
                "recover",
                "test@example.org",
                "/wrap",
                "/unwrap",
                environment="production",
                authorize_tls=True,
            )
            self.assertEqual(crypt.call_count, 1)
            self.assertEqual(exchange.call_count, 4)
            self.assertEqual(
                exchange.call_args.args[0],
                ["/usr/local/sbin/trust-kms-renew", "authorize"],
            )
            delivery = json.loads(exchange.call_args.args[1])
            self.assertEqual(delivery["instance"], expected["instance"])
            self.assertEqual(base64.b64decode(delivery["state"]), b"unchanged")

    def test_armed_tls_and_nonproduction_requests_rejected_before_token(self) -> None:
        for environment, mode in (
            ("staging", "recover"),
            ("production", "init"),
            ("production", "recover"),
        ):
            with (
                self.subTest(environment=environment, mode=mode),
                patch.object(
                    operator,
                    "exchange",
                    return_value=json.dumps(
                        {
                            "generation": "before-stop",
                            "mounted": True,
                            "timer": "active",
                            "production_renewal_paused": operator.acme.PRODUCTION_RENEWAL_PAUSED,
                        }
                    ).encode(),
                ),
                patch.object(
                    operator,
                    "tls_status",
                    return_value={
                        "tls_state": "active",
                        "kms_state": "locked",
                        "reload_supported": True,
                    },
                ),
                patch.object(operator, "require_store") as store,
                self.assertRaises(ValueError),
            ):
                operator.operate(
                    mode,
                    "test@example.org",
                    "/wrap",
                    "/unwrap",
                    environment=environment,
                    authorize_tls=True,
                )
            store.assert_not_called()


class ProcessRestartTests(unittest.TestCase):
    def test_authorized_listener_disappears_on_restart_and_old_epoch_is_rejected(
        self,
    ) -> None:
        key, cert = identity()
        script_directory = Path(__file__).resolve().parents[2] / "scripts"
        # Public disposable CA injection is a test harness API call, never a
        # production CLI switch or environment-variable bypass.
        program = (
            "import sys\nfrom pathlib import Path\nfrom unittest.mock import patch\n"
            "sys.path.insert(0, sys.argv[1])\nimport trust_kms_service as service\n"
            'with patch("homelab.trust_kms.tls.require_memory_policy"):\n'
            '    service.serve_locked(Path(sys.argv[2]), address="127.0.0.1:0", ca_file=Path(sys.argv[3]))\n'
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "tls.sock"
            ca = root / "public-ca.pem"
            ca.write_bytes(cert)
            old_instance: str | None = None
            for iteration in range(2):
                with subprocess.Popen(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        "-c",
                        program,
                        str(script_directory),
                        str(root / "control.sock"),
                        str(ca),
                    ]
                ) as process:
                    try:
                        deadline = time.monotonic() + 5
                        while True:
                            try:
                                status = tls.local("status", socket_path=path)
                                break
                            except OSError:
                                if (
                                    process.poll() is not None
                                    or time.monotonic() >= deadline
                                ):
                                    raise
                                time.sleep(0.01)
                        self.assertEqual(status["tls_state"], "disabled")
                        self.assertEqual(status["kms_state"], "locked")
                        self.assertNotEqual(status["instance"], old_instance)
                        instance = status["instance"]
                        assert isinstance(instance, str)
                        if iteration == 0:
                            active = tls.local(
                                "authorize-tls",
                                socket_path=path,
                                expected_instance=instance,
                                private_key=base64.b64encode(key).decode(),
                                certificate=base64.b64encode(cert + cert).decode(),
                            )
                            self.assertEqual(active["tls_state"], "active")
                            endpoint = active["endpoint"]
                            assert isinstance(endpoint, str)
                            with grpc.secure_channel(
                                endpoint,
                                grpc.ssl_channel_credentials(cert),
                                options=(
                                    ("grpc.ssl_target_name_override", tls.HOSTNAME),
                                ),
                            ) as channel:
                                grpc.channel_ready_future(channel).result(timeout=5)
                            old_instance = instance
                        else:
                            denied = tls.local(
                                "authorize-tls",
                                socket_path=path,
                                expected_instance=old_instance,
                                private_key=base64.b64encode(key).decode(),
                                certificate=base64.b64encode(cert + cert).decode(),
                            )
                            self.assertEqual(denied["error"], "FAILED_PRECONDITION")
                            self.assertEqual(
                                tls.local("status", socket_path=path)["tls_state"],
                                "disabled",
                            )
                    finally:
                        process.terminate()
                        try:
                            self.assertEqual(process.wait(timeout=10), 0)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            raise
                self.assertFalse(path.exists())


class MemoryPolicyTests(unittest.TestCase):
    def test_only_nonbacked_zram_is_accepted(self) -> None:
        header = "Filename Type Size Used Priority\n"
        cases = [
            ([header], False),
            ([header + "/dev/dm-1 partition 100 0 -2\n"], True),
            ([header + "/dev/zram0 partition 100 0 -2\n", "none\n"], False),
            ([header + "/dev/zram0 partition 100 0 -2\n", "/dev/sda\n"], True),
        ]
        for contents, rejected in cases:
            with (
                self.subTest(contents=contents),
                patch.object(Path, "read_text", side_effect=contents),
            ):
                if rejected:
                    with self.assertRaises(session.Denied):
                        tls.require_memory_policy()
                else:
                    tls.require_memory_policy()

    def test_unsafe_memory_policy_precedes_key_decode_and_binding(self) -> None:
        authority = daemon.Authority({})
        listener = tls.Listener(authority)
        message: dict[str, object] = {
            "protocol": 1,
            "action": "authorize-tls",
            "expected_instance": authority.status().instance,
            "private_key": "not-base64",
            "certificate": "not-base64",
        }
        with (
            patch.object(tls, "require_memory_policy", side_effect=session.Denied()),
            patch.object(tls, "verified") as verify,
            patch.object(transport, "listen_tls") as bind,
            self.assertRaises(session.Denied),
        ):
            listener.dispatch(message)
        verify.assert_not_called()
        bind.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
