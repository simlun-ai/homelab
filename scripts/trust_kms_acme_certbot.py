"""Build Certbot commands and validate the coordinator ACME workspace."""

import os
import re
import subprocess
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from trust_kms_acme_profile import profile

RAM_ROOT = Path("/run/trust-kms-acme")
HOSTNAME = "kms.k8s-aux.simlun.se"
CERTBOT_TIMEOUT = 150
# A pause limits existing production identities to verification only.
PRODUCTION_RENEWAL_PAUSED = False
CA_FILE = Path("/etc/ssl/certs/ca-certificates.crt")
CHAIN_LIMIT = 16384  # Same limit as the TLS listener.


def renewal_mode() -> str:
    return "verify-only" if PRODUCTION_RENEWAL_PAUSED else "certbot"


class AcmeError(ValueError):
    """A public diagnostic without child output or credentials."""


def require_noswap_mount(fd: int) -> None:
    mount_id = next(
        (
            line.split()[1]
            for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
            if line.startswith("mnt_id:")
        ),
        None,
    )
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        before, _, after = line.partition(" - ")
        if before.split()[0] == mount_id:
            filesystem, _source, options = after.split()
            if filesystem == "tmpfs" and "noswap" in options.split(","):
                return
    raise AcmeError("The ACME workspace must be on a tmpfs mounted with noswap.")


def require_coordinator_hardening() -> None:
    if Path("/proc/sys/kernel/core_pattern").read_text().strip() != "|/bin/false":
        raise AcmeError("Apply and verify the coordinator's core dump policy first.")
    for line in Path("/proc/swaps").read_text().splitlines()[1:]:
        device = line.split()[0]
        if not re.fullmatch(r"/dev/zram[0-9]+", device):
            raise AcmeError("The coordinator has non-zram swap enabled.")
        backing = Path("/sys/block", Path(device).name, "backing_dev")
        if backing.read_text().strip() != "none":
            raise AcmeError("The coordinator has zram writeback enabled.")


def certbot_command(
    workspace: Path, email: str, *, renew: bool, environment: str
) -> list[str]:
    command = [
        "/usr/bin/certbot",
        "--config",
        "/dev/null",
        "--server",
        profile(environment).server,
        "--config-dir",
        str(workspace / "config"),
        "--work-dir",
        str(workspace / "work"),
        "--logs-dir",
        str(workspace / "logs"),
        "--non-interactive",
        "--no-directory-hooks",
        "--cert-name",
        HOSTNAME,
        "--reuse-key",
    ]
    if renew:
        # Skip Certbot's delay during the bounded coordinator operation.
        if environment == "staging":
            return [*command, "renew", "--force-renewal", "--no-random-sleep-on-renew"]
        return [*command, "renew", "--no-random-sleep-on-renew"]
    return [
        *command,
        "certonly",
        "--agree-tos",
        "--email",
        email,
        "--dns-cloudflare",
        "--dns-cloudflare-credentials",
        str(workspace / "cloudflare.ini"),
        "--domains",
        HOSTNAME,
    ]


def inspect_certificate(
    workspace: Path, *, allow_expired: bool = False
) -> tuple[bytes, bytes]:
    lineage = workspace / "config/live" / HOSTNAME
    certificate = x509.load_pem_x509_certificate((lineage / "cert.pem").read_bytes())
    key = serialization.load_pem_private_key(
        (lineage / "privkey.pem").read_bytes(), password=None
    )
    names = certificate.extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    ).value.get_values_for_type(x509.DNSName)
    now = datetime.now(UTC)
    if (
        names != [HOSTNAME]
        or certificate.not_valid_before_utc > now
        or (not allow_expired and certificate.not_valid_after_utc <= now)
    ):
        raise AcmeError("The certificate has an unexpected name or validity period.")
    certificate_key = certificate.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    private_key_public = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    if certificate_key != private_key_public:
        raise AcmeError("The certificate and private key do not match.")
    return certificate.fingerprint(hashes.SHA256()), certificate_key


def public_leaf(fullchain: bytes) -> x509.Certificate:
    """Accept only a leaf and its ordered issuers, with no extra PEM or text."""
    if not 0 < len(fullchain) <= CHAIN_LIMIT:
        raise ValueError("Invalid public chain size")
    certs = x509.load_pem_x509_certificates(fullchain)
    if (
        len(certs) < 2
        or b"".join(cert.public_bytes(serialization.Encoding.PEM) for cert in certs)
        != fullchain
    ):
        raise ValueError("Expected certificate PEMs only")
    for child, issuer in pairwise(certs):
        child.verify_directly_issued_by(issuer)
    leaf = certs[0]
    if leaf.extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    ).value.get_values_for_type(x509.DNSName) != [HOSTNAME]:
        raise AcmeError("Unexpected certificate name")
    return leaf


def check_successor(previous: bytes, candidate: bytes) -> x509.Certificate:
    old = public_leaf(previous)
    new = public_leaf(candidate)
    if (
        old.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        != new.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        or new.not_valid_before_utc < old.not_valid_before_utc
        or new.not_valid_after_utc < old.not_valid_after_utc
    ):
        raise ValueError("Certificate key changed or certificate regressed")
    return new


def verify_chain(
    fullchain: bytes, *, allow_expired: bool = False, ca_file: Path = CA_FILE
) -> x509.Certificate:
    leaf = public_leaf(fullchain)
    if leaf.not_valid_before_utc > datetime.now(UTC):
        raise AcmeError("Future-dated certificate")
    pem = leaf.public_bytes(serialization.Encoding.PEM)
    fd = os.memfd_create("trust-kms-issuers", os.MFD_CLOEXEC)
    try:
        os.write(fd, fullchain[len(pem) :])
        os.lseek(fd, 0, os.SEEK_SET)
        subprocess.run(
            [
                "/usr/bin/openssl",
                "verify",
                "-CAfile",
                str(ca_file),
                "-no-CApath",
                "-no-CAstore",
                "-purpose",
                "sslserver",
                "-verify_hostname",
                HOSTNAME,
                *(["-no_check_time"] if allow_expired else []),
                "-untrusted",
                f"/proc/self/fd/{fd}",
            ],
            pass_fds=(fd,),
            env={"PATH": "/usr/bin:/bin", "OPENSSL_CONF": "/dev/null"},
            input=pem,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        raise AcmeError(
            "Production certificate chain verification failed against system trust."
        ) from None
    finally:
        os.close(fd)
    return leaf
