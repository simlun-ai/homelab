"""Test enrollment with disposable Kubernetes service account keys."""

import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from homelab.talos import jwt_issuer

ISSUER = "https://issuer.test:6443"


def encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


class IssuerTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "openbao/jwt-issuer.json"
        public = rsa.generate_private_key(65537, 2048).public_key()
        fmt = serialization.PublicFormat.SubjectPublicKeyInfo
        self.pem = public.public_bytes(serialization.Encoding.PEM, fmt).decode()
        self.kid = encode(
            hashlib.sha256(
                public.public_bytes(serialization.Encoding.DER, fmt)
            ).digest()
        )
        self.key = {
            "kid": self.kid,
            "alg": "RS256",
            "kty": "RSA",
            "use": "sig",
            "n": encode(public.public_numbers().n.to_bytes(256, "big")),
            "e": "AQAB",
        }
        self.keys = [self.key]

    def get(self, path: str) -> bytes:
        if path == "/.well-known/openid-configuration":
            return json.dumps(
                {"issuer": ISSUER, "jwks_uri": "https://elsewhere.test/keys"}
            ).encode()
        self.assertEqual(path, "/openid/v1/jwks")
        return json.dumps({"keys": self.keys}).encode()

    def test_only_verified_public_fields_written(self) -> None:
        self.key["extra"] = "excluded"
        content = jwt_issuer.enroll(self.path, ISSUER, self.get)
        self.assertEqual(
            json.loads(content),
            {
                "issuer": ISSUER,
                "algorithms": ["RS256"],
                "publicKeys": {self.kid: self.pem},
            },
        )
        self.assertEqual(self.path.read_text(), content)

    def test_invalid_input_preserves_previous_record(self) -> None:
        original = jwt_issuer.enroll(self.path, ISSUER, self.get)
        with self.assertRaises(ValueError):
            jwt_issuer.enroll(self.path, "https://other.test", self.get)
        for keys in (
            [],
            [self.key, self.key],
            [self.key | {"kid": "wrong"}],
            [self.key | {"alg": "RS512"}],
        ):
            self.keys = keys
            with self.assertRaises(ValueError):
                jwt_issuer.enroll(self.path, ISSUER, self.get)
            self.assertEqual(self.path.read_text(), original)
