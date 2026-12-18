"""Bounded JSON requests to the homelab OpenBao API."""

import json
import ssl
from contextlib import closing
from http.client import HTTPSConnection
from typing import cast

_HOST = "bao.k8s-aux.simlun.se"
_TIMEOUT_SECONDS = 10
_MAX_RESPONSE_BYTES = 64 * 1024


class APIError(RuntimeError):
    """Keep the HTTP status without exposing the response body."""

    def __init__(self, status: int) -> None:
        super().__init__(f"OpenBao request failed with HTTP {status}")
        self.status = status


class Client:
    def __init__(self, token: str) -> None:
        self._token = token
        self._tls = ssl.create_default_context()

    def request(
        self, method: str, path: str, payload: dict[str, object] | None = None
    ) -> object:
        """Send one request to a path relative to /v1/ without retries."""
        body = None if payload is None else json.dumps(payload)
        with closing(
            HTTPSConnection(_HOST, timeout=_TIMEOUT_SECONDS, context=self._tls)
        ) as connection:
            connection.request(
                method,
                f"/v1/{path}",
                body,
                {"X-Vault-Token": self._token, "Content-Type": "application/json"},
            )
            with closing(connection.getresponse()) as response:
                if response.status not in (200, 204):
                    raise APIError(response.status)
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise ValueError("OpenBao response exceeded the limit")
        try:
            return json.loads(raw) if raw else None
        except (ValueError, RecursionError):
            raise ValueError("Invalid OpenBao JSON response") from None


def read_data(client: Client, path: str) -> dict[str, object] | None:
    """Return a JSON data object. Only an HTTP 404 means absence."""
    try:
        result = client.request("GET", path)
    except APIError as error:
        if error.status == 404:
            return None
        raise
    if isinstance(result, dict):
        data = cast(dict[str, object], result).get("data")
        if isinstance(data, dict):
            return cast(dict[str, object], data)
    raise ValueError("Invalid OpenBao data response")
