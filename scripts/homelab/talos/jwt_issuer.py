"""Build a public OpenBao verification record from Kubernetes issuer discovery."""

import base64
import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import cast

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey, RSAPublicNumbers

from .authority import field


def discover(get: Callable[[str], bytes]) -> tuple[str, str, list[object]]:
    discovery = json.loads(get("/.well-known/openid-configuration"))
    issuer = field(discovery, "issuer")
    uri = field(discovery, "jwks_uri")
    # Keep both requests on the authenticated API even if discovery advertises another host.
    keys = field(json.loads(get("/openid/v1/jwks")), "keys")
    if not isinstance(issuer, str) or not issuer or not isinstance(uri, str):
        raise ValueError("Invalid service account discovery")
    if not isinstance(keys, list) or not keys:
        raise ValueError("Missing service account public keys")
    return issuer, uri, cast(list[object], keys)


def integer(value: object) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid RSA parameter")
    return int.from_bytes(
        base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)), "big"
    )


def key_id(public: RSAPublicKey) -> str:
    if public.key_size < 2048:
        raise ValueError("RSA signing key too small")
    fmt = serialization.PublicFormat.SubjectPublicKeyInfo
    der = public.public_bytes(serialization.Encoding.DER, fmt)
    # Kubernetes keyIDFromPublicKey hashes DER SubjectPublicKeyInfo.
    kid = base64.urlsafe_b64encode(hashlib.sha256(der).digest()).decode().rstrip("=")
    return kid


def verification_keys(path: Path, expected_issuer: str) -> list[str]:
    """Revalidate the reviewed enrollment before sending keys to OpenBao."""
    record: object = json.loads(path.read_text())
    keys = field(record, "publicKeys")
    if (
        field(record, "issuer") != expected_issuer
        or field(record, "algorithms") != ["RS256"]
        or not isinstance(keys, dict)
        or not keys
    ):
        raise ValueError("Invalid issuer record")
    result: list[str] = []
    for kid, pem in cast(dict[str, object], keys).items():
        if not isinstance(pem, str):
            raise ValueError("Invalid public key")
        public = serialization.load_pem_public_key(pem.encode())
        if not isinstance(public, RSAPublicKey) or key_id(public) != kid:
            raise ValueError("Invalid public signing key ID")
        # Only send a freshly serialized public key to the JWT mount.
        result.append(
            public.public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode()
            .strip()
        )
    return sorted(result)


def public_keys(keys: list[object]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key in keys:
        if (
            field(key, "kty") != "RSA"
            or field(key, "alg") != "RS256"
            or field(key, "use") != "sig"
        ):
            raise ValueError("Expected an RS256 signing key")
        public = RSAPublicNumbers(
            integer(field(key, "e")), integer(field(key, "n"))
        ).public_key()
        kid = key_id(public)
        if kid != field(key, "kid") or kid in result:
            raise ValueError("Mismatched or duplicate Kubernetes signing key ID")
        result[kid] = public.public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ).decode()
    if not result:
        raise ValueError("Empty signing key set")
    return result


def enroll(path: Path, expected_issuer: str, get: Callable[[str], bytes]) -> str:
    issuer, _, keys = discover(get)
    if issuer != expected_issuer:
        raise ValueError("Unexpected service account issuer")
    record = {
        "issuer": issuer,
        "algorithms": ["RS256"],
        "publicKeys": public_keys(keys),
    }
    content = json.dumps(record, indent=2, sort_keys=True) + "\n"
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Refusing symlinked issuer path")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        out.write(content)
    Path(out.name).replace(path)
    return content
