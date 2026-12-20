"""Probe Trust services by their LAN DNS names and verify TLS."""

import http.client
import json
import socket
import ssl

from smoke_support import TIMEOUT, TrustCase, mapping


class LanEndpoints(TrustCase):
    report_group = "LanEndpoints"

    def grpc_tls_ready(self, host: str) -> None:
        context = ssl.create_default_context()
        context.set_alpn_protocols(["h2"])
        try:
            with socket.create_connection((host, 443), timeout=TIMEOUT) as connection:
                with context.wrap_socket(connection, server_hostname=host) as tls:
                    self.assertTrue(
                        tls.selected_alpn_protocol() == "h2",
                        f"{host} did not negotiate HTTP/2",
                    )
        except OSError:
            raise AssertionError(f"{host}:443 failed DNS, connection or TLS") from None


class BootstrapKms(LanEndpoints):
    def test_trust_bootstrap_kms_accepts_tls_with_http2(self) -> None:
        # The coordinator's key window can stay locked during this TLS probe.
        self.grpc_tls_ready("kms.k8s-aux.simlun.se")


class WorkloadEndpoints(LanEndpoints):
    def https_get(self, host: str, path: str, *, read_body: bool = False) -> bytes:
        connection = http.client.HTTPSConnection(host, timeout=TIMEOUT)
        try:
            connection.request("GET", path)
            with connection.getresponse() as response:
                self.assertEqual(
                    response.status,
                    200,
                    f"https://{host}{path} did not return HTTP 200",
                )
                return response.read(4096) if read_body else b""
        except (OSError, http.client.HTTPException):
            raise AssertionError(
                f"https://{host}{path} failed DNS, TLS or HTTP"
            ) from None
        finally:
            connection.close()

    def test_openbao_initialized_and_unsealed(self) -> None:
        health = mapping(
            json.loads(
                self.https_get(
                    "bao.k8s-aux.simlun.se", "/v1/sys/health", read_body=True
                )
            )
        )
        self.assertTrue(
            health.get("initialized") is True and health.get("sealed") is False,
            "Expected production OpenBao to be initialized and unsealed",
        )

    def test_zot_serves_anonymous_registry_requests(self) -> None:
        self.https_get("registry.k8s-aux.simlun.se", "/v2/")

    def test_headlamp_serves_its_page(self) -> None:
        self.https_get("headlamp-trust.k8s-aux.simlun.se", "/")

    def test_backup_kms_accepts_tls_with_http2(self) -> None:
        self.grpc_tls_ready("kms-backup.k8s-aux.simlun.se")
