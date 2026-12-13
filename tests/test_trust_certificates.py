"""Exercise the Trust publisher inventory and OpenBao policy boundaries."""

import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import trust_certificates


class CertificatePublishers(unittest.TestCase):
    def test_isolated_policies(self) -> None:
        inventory = [
            {"cluster": "east", "service": "docs", "dnsNames": ["a.test", "b.test"]},
            {"cluster": "west", "service": "docs", "dnsNames": ["c.test"]},
        ]
        with patch.object(Path, "read_text", return_value=json.dumps(inventory)):
            args = trust_certificates.policy_args()
            self.assertEqual(
                trust_certificates.publishers()["cert-east-docs"]["dnsNames"],
                ["a.test", "b.test"],
            )
        script = trust_certificates.trust_clients.SCOPE / "openbao/bootstrap.sh"
        fake = """
bao() {
    echo "$@"
    if [ "$1" = policy ]; then cat; fi
}
"""
        output = subprocess.check_output(
            ["sh", "-ec", fake + script.read_text(), "bootstrap", *args],
            input="dummy\n",
            text=True,
        )
        for cluster in ("east", "west"):
            name = f"cert-{cluster}-docs"
            policy = output.split(f"policy write trust-eso-{name} -\n")[1].splitlines()
            self.assertEqual(
                [line.split('"')[1] for line in policy[:3]],
                [
                    "auth/token/lookup-self",
                    f"workload-kv/data/{cluster}/docs/tls",
                    f"workload-kv/metadata/{cluster}/docs/tls",
                ],
            )
            self.assertIn(f"write auth/trust-eso/role/{name} ", policy[3])
            self.assertIn(f"bound_service_account_namespaces={name} ", policy[3])
            self.assertIn(f"token_policies=trust-eso-{name} ", policy[3])

    def test_unsafe_or_duplicate_publisher_rejected(self) -> None:
        for service in ("*", "../other", "docs"):
            entry = {"cluster": "east", "service": service, "dnsNames": ["a.test"]}
            with patch.object(
                Path, "read_text", return_value=json.dumps([entry, entry])
            ):
                with self.assertRaisesRegex(
                    ValueError, "Duplicate" if service == "docs" else "Invalid"
                ):
                    trust_certificates.policy_args()
