"""Verify the shared OpenBao transport without connecting to a server."""

import json
import ssl
import unittest
from unittest.mock import Mock, patch

from homelab import openbao


@patch("homelab.openbao.HTTPSConnection")
class OpenBaoClientTests(unittest.TestCase):
    def test_authenticated_json_request_over_verified_https(
        self, connect: Mock
    ) -> None:
        connection = connect.return_value
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"data":{"version":1}}'
        payload: dict[str, object] = {"data": {"value": "fixture"}}
        result = openbao.Client("fixture-token").request(
            "POST", "kv/data/demo", payload
        )
        self.assertEqual(result, {"data": {"version": 1}})
        tls = connect.call_args.kwargs["context"]
        self.assertTrue(tls.check_hostname)
        self.assertEqual(tls.verify_mode, ssl.CERT_REQUIRED)
        connect.assert_called_once_with(
            "bao.k8s-aux.simlun.se", timeout=10, context=tls
        )
        connection.request.assert_called_once_with(
            "POST",
            "/v1/kv/data/demo",
            json.dumps(payload),
            {"X-Vault-Token": "fixture-token", "Content-Type": "application/json"},
        )
        response.close.assert_called_once()
        connection.close.assert_called_once()

    def test_no_content(self, connect: Mock) -> None:
        connection = connect.return_value
        response = connection.getresponse.return_value
        response.status = 204
        response.read.return_value = b""
        self.assertIsNone(openbao.Client("fixture").request("GET", "demo"))
        self.assertIsNone(connection.request.call_args.args[2])

    def test_response_limit_includes_exactly_64_kib(self, connect: Mock) -> None:
        response = connect.return_value.getresponse.return_value
        response.status = 200
        raw = b"{}".ljust(65536)
        response.read.side_effect = [raw, raw + b" "]
        client = openbao.Client("fixture")
        self.assertEqual(client.request("GET", "demo"), {})
        response.read.assert_called_once_with(65537)
        with self.assertRaisesRegex(ValueError, "exceeded the limit"):
            client.request("GET", "demo")

    def test_malformed_json_does_not_expose_response(self, connect: Mock) -> None:
        response = connect.return_value.getresponse.return_value
        response.status = 200
        for raw in (b'{"value":"fixture"', b"\xff", b"[" * 10000):
            with self.subTest(raw_length=len(raw)):
                response.read.return_value = raw
                with self.assertRaisesRegex(
                    ValueError, "^Invalid OpenBao JSON response$"
                ):
                    openbao.Client("fixture-token").request("GET", "demo")

    def test_http_errors_preserve_only_status_and_never_redirect(
        self, connect: Mock
    ) -> None:
        connection = connect.return_value
        response = connection.getresponse.return_value
        for status in (307, 400, 403, 404, 409, 500):
            with self.subTest(status=status):
                connection.reset_mock()
                response.status = status
                with self.assertRaises(openbao.APIError) as caught:
                    openbao.Client("fixture-token").request("GET", "demo")
                self.assertEqual(caught.exception.status, status)
                self.assertEqual(
                    str(caught.exception), f"OpenBao request failed with HTTP {status}"
                )
                response.read.assert_not_called()
                response.close.assert_called_once()
                connection.request.assert_called_once()
                connection.close.assert_called_once()

    def test_timeout_closes_connection_without_replaying_write(
        self, connect: Mock
    ) -> None:
        connection = connect.return_value
        connection.getresponse.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            openbao.Client("fixture").request("POST", "demo", {"value": "fixture"})
        connection.request.assert_called_once()
        connection.close.assert_called_once()
