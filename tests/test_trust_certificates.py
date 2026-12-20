"""Exercise the Trust publisher inventory and OpenBao policy boundaries."""

import subprocess
import unittest
from unittest.mock import patch

import trust_certificates
import trust_openbao
from homelab.secret_inventory import Certificate, Declaration, Generate, Inventory


class CertificatePublishers(unittest.TestCase):
    def test_isolated_policies(self) -> None:
        inventory = Inventory((), {})
        for cluster, names in (("east", ("a.test", "b.test")), ("west", ("c.test",))):
            key = f"{cluster}/docs/tls"
            cert = Certificate("letsencrypt-production", names, key)
            inventory.openbao[f"workload-kv/{key}"] = Declaration(
                "Docs TLS", cert, "reissue", ("scripts/trust_certificates.py",)
            )
        inventory.openbao["workload-kv/east/docs/password"] = Declaration(
            "Password", Generate("hex", 32), "snapshot", ("scripts/consumer.py",)
        )
        values = trust_certificates.helm_values(inventory)
        self.assertEqual(set(values), {"cert-east-docs", "cert-west-docs"})
        self.assertEqual(values["cert-east-docs"]["dnsNames"], ["a.test", "b.test"])
        with patch.object(
            trust_openbao, "load_inventory", return_value=inventory
        ) as load:
            args = trust_openbao.workload_policy_args()
        load.assert_called_once_with()
        self.assertEqual(
            args[2:],
            ["cert-east-docs", "east/docs/tls", "cert-west-docs", "west/docs/tls"],
        )
        script = trust_openbao.trust_clients.SCOPE / "openbao/bootstrap.sh"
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
        self.assertIn(
            f"policy write trust-workload-check -\n{args[0]}"
            f"policy write trust-workload-seed -\n{args[1]}"
            "policy write trust-zot-publisher -\n",
            output,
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

    def test_factory_issuer_matches_declarations(self) -> None:
        template = (
            trust_openbao.trust_clients.SCOPE
            / "helm/charts/certificate-factory/templates/certificate.yaml"
        )
        for cert in trust_certificates.publishers(trust_openbao.load_inventory()):
            self.assertIn(
                f"issuerRef:\n    name: {cert.issuer}\n", template.read_text()
            )
