"""Verify Trust's Cloudflare DNS-01 solver with a fresh staging certificate."""

import argparse
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_clients
import trust_clients
from homelab.talos import bootstrap, config, credentials

STAGING = "letsencrypt-staging"
CERTIFICATE = "dns01-check"


def check(kubectl: str, fd: int, cache: Path, cache_fd: int) -> bool:
    def run(*args: str, data: bytes = b"", timeout: int = 30) -> bytes:
        return subprocess.run(
            [
                kubectl,
                "--kubeconfig",
                f"/proc/self/fd/{fd}",
                "--cache-dir",
                str(cache),
                *args,
            ],
            input=data,
            pass_fds=(fd, cache_fd),
            env={"HOME": str(cache), "TMPDIR": str(cache), "KUBECTL_KUBERC": "false"},
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=timeout,
        ).stdout

    namespace = "trust-acme-check-" + secrets.token_hex(10)
    hostname = f"{namespace}.k8s-aux.simlun.se"
    certificate = {
        "apiVersion": "cert-manager.io/v1",
        "kind": "Certificate",
        "metadata": {"name": CERTIFICATE, "namespace": namespace},
        "spec": {
            "secretName": f"{CERTIFICATE}-tls",
            "dnsNames": [hostname],
            "issuerRef": {"kind": "ClusterIssuer", "name": STAGING},
        },
    }
    stage = "issuer readiness"
    try:
        run(
            "wait",
            "--for=condition=Ready",
            "--timeout=120s",
            f"clusterissuer/{STAGING}",
            "clusterissuer/letsencrypt-production",
            timeout=135,
        )
        stage = "namespace creation"
        print(f"Testing staging DNS-01 for {hostname}", flush=True)
        run("create", "namespace", namespace)
    except (OSError, subprocess.SubprocessError, KeyboardInterrupt):
        print(f"FAIL at {stage}. No certificate requested.", file=sys.stderr)
        return False

    # Only delete a namespace whose creation we confirmed.
    passed = False
    try:
        stage = "certificate creation"
        run("-n", namespace, "create", "-f", "-", data=json.dumps(certificate).encode())
        stage = "staging issuance"
        run(
            "-n",
            namespace,
            "wait",
            "--for=condition=Ready",
            "--timeout=300s",
            f"certificate/{CERTIFICATE}",
            timeout=315,
        )
        print(f"PASS staging certificate Ready for {hostname}", flush=True)
        passed = True
    except (OSError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        print(f"FAIL at {stage} ({type(exc).__name__}).", file=sys.stderr)
        if not isinstance(exc, KeyboardInterrupt):
            try:
                # Avoid Secret data, free-form messages and raw client errors.
                status = run(
                    "-n",
                    namespace,
                    "get",
                    "certificate,certificaterequest,order,challenge",
                    "-o",
                    "custom-columns=KIND:.kind,NAME:.metadata.name,"
                    "STATE:.status.state,PRESENTED:.status.presented,"
                    "CONDITIONS:.status.conditions[*].type,"
                    "STATUS:.status.conditions[*].status",
                )
                print(status.decode(errors="replace").rstrip(), file=sys.stderr)
            except (OSError, subprocess.SubprocessError):
                print("Could not retrieve ACME status.", file=sys.stderr)
    finally:
        try:
            run("delete", "namespace", namespace, "--timeout=90s", timeout=105)
            print(f"Deleted namespace {namespace}.")
        except (OSError, subprocess.SubprocessError, KeyboardInterrupt):
            print(f"FAIL cleanup. Check namespace {namespace}.", file=sys.stderr)
            passed = False
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        bootstrap.harden()
        os.umask(0o077)
        kubectl = bootstrap.executable(trust_clients.SCOPE / "bin/kubectl", "kubectl")
        with (
            credentials.ram_directory(args.ram_root) as (cache, cache_fd),
            config.memory_file(
                cluster_clients.get_kubeconfig("trust", args.ram_root)
            ) as fd,
        ):
            return 0 if check(kubectl, fd, cache, cache_fd) else 1
    except bootstrap.PreflightError as exc:
        print(f"Trust DNS-01 preflight failed: {exc}", file=sys.stderr)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        print("Trust DNS-01 client setup failed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
