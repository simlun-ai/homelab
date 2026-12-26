"""Report TLS certificate lifetimes for one cluster or UPS coordinator."""

import argparse
import base64
import json
import os
import socket
import ssl
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_clients as clients
import trust_certificates
import trust_kms_acme_certbot as acme
import trust_kms_acme_state_operator as operator
from homelab.openbao_consumers import load_consumers
from homelab.secret_inventory import load_inventory
from homelab.talos import authority, bootstrap, config, credentials, session

# Only connect to reviewed LAN hosts. Certificate SANs can name arbitrary machines.
TRUST_HOSTS = {
    "openbao/openbao-api": "bao.k8s-aux.simlun.se",
    "headlamp/headlamp": "headlamp-trust.k8s-aux.simlun.se",
    "talos-kms/talos-backup": "kms-backup.k8s-aux.simlun.se",
    "zot/zot": "registry.k8s-aux.simlun.se",
}
READ_ERRORS = (
    OSError,
    ValueError,
    RuntimeError,
    KeyError,
    TypeError,
    subprocess.SubprocessError,
)


@dataclass(frozen=True)
class Row:
    name: str
    expiry: datetime | None
    renewal: datetime | None = None
    source: str = "Unknown"
    problem: bool = False
    not_before: datetime | None = None

    @classmethod
    def from_certificate(
        cls, name: str, cert: x509.Certificate, source: str, *, problem: bool = False
    ) -> "Row":
        return cls(
            name,
            cert.not_valid_after_utc,
            source=source,
            problem=problem,
            not_before=cert.not_valid_before_utc,
        )


def timestamp(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError()
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError()
    return parsed.astimezone(UTC)


def certbot_row(name: str, start: datetime, end: datetime) -> Row:
    # Certbot 4 default eligibility. The scheduler may check later.
    lifetime = end - start
    if lifetime <= timedelta(0):
        raise ValueError()
    lead = lifetime / (2 if lifetime < timedelta(days=10) else 3)
    return Row(name, end, end - lead, "Certbot estimate", not_before=start)


def countdown(date: datetime | None, now: datetime) -> str:
    if date is None:
        return "-"
    if date == now:
        return "now"
    sign = "-" if date < now else ""
    remaining = abs(date - now)
    if remaining.days:
        return f"{sign}{remaining.days}d"
    if remaining.seconds >= 3600:
        return f"{sign}{remaining.seconds // 3600}h"
    if remaining.seconds >= 60:
        return f"{sign}{remaining.seconds // 60}m"
    return f"{sign}<1m"


def render(rows: list[Row], now: datetime) -> str:
    table = [
        (
            "Certificate",
            "NotBefore UTC",
            "Expires UTC",
            "TTL",
            "Renewal UTC",
            "Renew in",
            "Source / status",
        )
    ]
    for row in sorted(
        rows, key=lambda r: (r.expiry or datetime.max.replace(tzinfo=UTC), r.name)
    ):
        table.append(
            (
                row.name,
                row.not_before.date().isoformat() if row.not_before else "-",
                row.expiry.date().isoformat() if row.expiry else "Unknown",
                countdown(row.expiry, now),
                row.renewal.date().isoformat() if row.renewal else "-",
                countdown(row.renewal, now),
                row.source,
            )
        )
    widths = [max(map(len, column)) for column in zip(*table, strict=True)]
    return "\n".join(
        "  ".join(
            value.rjust(width) if i in (3, 5) else value.ljust(width)
            for i, (value, width) in enumerate(zip(line, widths, strict=True))
        ).rstrip()
        for line in table
    )


def served(host: str, port: int = 443, ca: bytes | None = None) -> x509.Certificate:
    context = ssl.create_default_context(cadata=ca.decode("ascii") if ca else None)
    context.set_alpn_protocols(["h2", "http/1.1"])
    with socket.create_connection((host, port), timeout=5) as connection:
        with context.wrap_socket(connection, server_hostname=host) as tls:
            der = tls.getpeercert(binary_form=True)
            if not der:
                raise ValueError()
            return x509.load_der_x509_certificate(der)


def coordinator_rows() -> list[Row]:
    rows: list[Row] = []
    fingerprint = None
    try:
        status = json.loads(
            operator.exchange(
                ["/usr/local/sbin/trust-kms-acme-record", "status", "production"],
                b"",
                limit=4096,
            )
        )
        start = timestamp(status["saved_cert_not_before"])
        end = timestamp(status["saved_cert_not_after"])
        if start and end:
            fingerprint = status["saved_fingerprint"]
            if not isinstance(fingerprint, str) or len(fingerprint) != 64:
                raise ValueError()
            rows.append(certbot_row("KMS saved", start, end))
        elif start or end or status["saved_fingerprint"] is not None:
            raise ValueError()
    except READ_ERRORS:
        fingerprint = None
        rows.append(Row("KMS saved", None, source="Status unavailable", problem=True))
    try:
        leaf = served(acme.HOSTNAME)
        if fingerprint == leaf.fingerprint(hashes.SHA256()).hex():
            rows[0] = replace(rows[0], name="KMS saved + served")
        elif fingerprint:
            rows.append(
                Row.from_certificate("KMS served", leaf, "MISMATCH", problem=True)
            )
        else:
            rows.append(
                certbot_row(
                    "KMS served", leaf.not_valid_before_utc, leaf.not_valid_after_utc
                )
            )
    except READ_ERRORS:
        rows.append(Row("KMS served", None, source="TLS unavailable", problem=True))
    return rows


type Get = Callable[[*tuple[str, ...]], bytes]


def endpoint_rows(get: Get, row: Row, secret: str, hosts: tuple[str, ...]) -> list[Row]:
    namespace = row.name.split("/")[0]
    saved = None
    try:
        data = get(
            "-n", namespace, "secret", secret, "-o", r"jsonpath={.data.tls\.crt}"
        )
        saved = x509.load_pem_x509_certificate(base64.b64decode(data, validate=True))
        start, expiry = saved.not_valid_before_utc, saved.not_valid_after_utc
        if (row.expiry and row.expiry != expiry) or (
            row.not_before and row.not_before != start
        ):
            row = Row.from_certificate(
                row.name, saved, "Stale Certificate status", problem=True
            )
        else:
            row = replace(row, not_before=start, expiry=expiry)
    except READ_ERRORS:
        row = replace(row, source="Secret unavailable", problem=True)
    rows = [row]
    for host in hosts:
        try:
            leaf = served(host)
            if saved is None or leaf != saved:
                detail = "MISMATCH" if saved else "Served only"
                rows.append(Row.from_certificate(host, leaf, detail, problem=True))
        except READ_ERRORS:
            rows.append(Row(host, None, source="TLS unavailable", problem=True))
    return rows


def managed_row(item: dict[str, object]) -> Row:
    meta = item["metadata"]
    name = f"{authority.field(meta, 'namespace')}/{authority.field(meta, 'name')}"
    status = cast(dict[str, object], item.get("status") or {})
    start = timestamp(status.get("notBefore"))
    expiry = timestamp(status.get("notAfter"))
    renewal = timestamp(status.get("renewalTime"))
    if not expiry:
        return Row(name, None, source="Pending", problem=True, not_before=start)
    conditions = cast(list[dict[str, object]], status.get("conditions", []))
    if any(c.get("type") == "Ready" and c.get("status") != "True" for c in conditions):
        return Row(name, expiry, renewal, "Not ready", problem=True, not_before=start)
    return Row(
        name,
        expiry,
        renewal,
        "cert-manager" if renewal else "Unscheduled",
        not_before=start,
    )


def cluster_rows(cluster: str, get: Get) -> list[Row]:
    rows: list[Row] = []
    remaining = dict(TRUST_HOSTS) if cluster == "trust" else {}
    try:
        data = json.loads(
            get("certificates.cert-manager.io", "--all-namespaces", "-o", "json")
        )
        items: list[dict[str, object]] = data["items"]
        if not items:
            rows.append(
                Row("cert-manager", None, source="No Certificates", problem=True)
            )
    except READ_ERRORS:
        items = []
        rows.append(
            Row("cert-manager", None, source="Discovery incomplete", problem=True)
        )
    for item in items:
        try:
            row = managed_row(item)
            if row.name in remaining:
                secret = authority.field(item["spec"], "secretName")
                if not isinstance(secret, str):
                    raise ValueError()
                rows.extend(endpoint_rows(get, row, secret, (remaining.pop(row.name),)))
            else:
                rows.append(row)
        except READ_ERRORS:
            rows.append(
                Row("cert-manager", None, source="Invalid Certificate", problem=True)
            )
    for host in remaining.values():
        try:
            rows.append(
                Row.from_certificate(
                    host, served(host), "Certificate missing", problem=True
                )
            )
        except READ_ERRORS:
            rows.append(Row(host, None, source="TLS unavailable", problem=True))
    if cluster == "backup":
        consumers = load_consumers(clients.CLUSTERS / cluster)
        for cert in trust_certificates.publishers(load_inventory()):
            for consumer in consumers.values():
                if cert.remote_key in consumer.read:
                    row = Row(
                        f"{consumer.namespace}/{consumer.name}",
                        None,
                        source=f"See Trust/{cert.publisher}",
                    )
                    rows.extend(endpoint_rows(get, row, consumer.name, cert.dns_names))
    return rows


def cluster_report(cluster: str, ram_root: Path) -> list[Row]:
    profile = clients.profile_for(cluster)
    active = session.resolve(cluster, ram_root, profile.node, profile.endpoint)
    if active:
        talos, kube = active.talosconfig, active.kubeconfig
    else:
        talos = clients.get_talos_client(cluster, ram_root)
        with config.memory_file(talos) as fd:
            kube = clients.kubeconfig_from_talos_client(cluster, fd)
    with (
        config.memory_file(kube) as kube_fd,
        credentials.ram_directory(ram_root) as (_, cache_fd),
    ):

        def get(*args: str) -> bytes:
            return bootstrap.capture_bundle(
                [
                    str(clients.CLUSTERS / cluster / "bin/kubectl"),
                    "--kubeconfig",
                    f"/proc/self/fd/{kube_fd}",
                    "--cache-dir",
                    f"/proc/self/fd/{cache_fd}",
                    "--request-timeout=8s",
                    "get",
                    *args,
                ],
                timeout=12,
                pass_fds=(kube_fd, cache_fd),
            )

        rows = cluster_rows(cluster, get)

    context = authority.field(
        authority.field(authority.load(talos), "contexts"), cluster
    )
    target = cast(list[object], authority.field(authority.load(kube), "clusters"))[0]
    endpoint = urlsplit(profile.endpoint)
    for label, host, port, ca in (
        ("Talos API", profile.node, 50000, authority.field(context, "ca")),
        (
            "Kubernetes API",
            endpoint.hostname,
            endpoint.port,
            authority.field(
                authority.field(target, "cluster"), "certificate-authority-data"
            ),
        ),
    ):
        try:
            if not host or not port:
                raise ValueError()
            pem = authority.decode(ca)
            issuer = x509.load_pem_x509_certificate(pem)
            rows.append(Row.from_certificate(f"{label} CA", issuer, "CA"))
            leaf = served(host, port, pem)
            rows.append(Row.from_certificate(label, leaf, "Platform managed"))
        except READ_ERRORS:
            rows.append(Row(label, None, source="TLS unavailable", problem=True))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("ups-aux", "trust", "backup"))
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        os.umask(0o077)
        if args.scope == "ups-aux":
            rows = coordinator_rows()
        else:
            bootstrap.harden()
            rows = cluster_report(args.scope, args.ram_root)
        now = datetime.now(UTC)
        print(render(rows, now))
        if args.scope == "ups-aux":
            print(
                "Certbot dates estimate eligibility. Use kms-renewal-status to check the timer."
            )
        return int(
            any(row.problem or (row.expiry and row.expiry <= now) for row in rows)
        )
    except bootstrap.PreflightError as exc:
        print(f"Certificate report preflight failed: {exc}", file=sys.stderr)
    except Exception:
        # Never echo Kubernetes responses or credential parsing errors.
        print(
            f"Could not read the {args.scope} certificate inventory.", file=sys.stderr
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
