"""Use the same certificate declarations for Helm, OpenBao and Trust smoke tests."""

from collections.abc import Iterator

from homelab.secret_inventory import Certificate, Inventory


def publishers(inventory: Inventory) -> Iterator[Certificate]:
    # OpenBao declaration: secrets/openbao/workload-kv/backup/garage/tls.yaml
    # OpenBao declaration: secrets/openbao/workload-kv/backup/headlamp/tls.yaml
    for entry in inventory.openbao.values():
        if isinstance(entry.provision, Certificate):
            yield entry.provision


def helm_values(inventory: Inventory) -> dict[str, dict[str, object]]:
    """Only pass the existing chart inputs. The chart fixes the issuer."""
    return {
        cert.publisher: {"dnsNames": list(cert.dns_names), "remoteKey": cert.remote_key}
        for cert in publishers(inventory)
    }


def policy_args(inventory: Inventory) -> list[str]:
    """Pass namespace and KV key pairs to the workload bootstrap script."""
    args: list[str] = []
    for cert in publishers(inventory):
        args.extend((cert.publisher, cert.remote_key))
    return args
