"""Install or rotate Trust cert-manager's wrapped Cloudflare DNS token."""

import argparse
import base64
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_clients
import trust_clients
from homelab.talos import bootstrap, config, credentials

NAMESPACE = "cert-manager"
SECRET = "trust-cert-manager-cloudflare"


def install_token(ram_root: Path) -> None:
    record = trust_clients.CLOUDFLARE_RECORD
    bootstrap.require_private_repository(root=trust_clients.ROOT, record=record)
    if record.is_symlink() or not record.is_file():
        raise bootstrap.PreflightError("Enroll the Trust cert-manager DNS token first")
    kubectl = bootstrap.executable(trust_clients.SCOPE / "bin/kubectl", "kubectl")
    with (
        credentials.ram_directory(ram_root) as (cache, cache_fd),
        config.memory_file(cluster_clients.get_kubeconfig("trust", ram_root)) as fd,
    ):
        token = trust_clients.recover_cloudflare_token()
        # Claim only the DNS token field, including on the first rotation
        # after the Kubernetes provider relinquishes the Secret.
        document = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"namespace": NAMESPACE, "name": SECRET},
            "data": {"api-token": base64.b64encode(token.encode("ascii")).decode()},
        }
        subprocess.run(
            [
                kubectl,
                "--kubeconfig",
                f"/proc/self/fd/{fd}",
                "--cache-dir",
                str(cache),
                "apply",
                "--server-side",
                "--field-manager=homelab-cert-manager",
                "--force-conflicts",
                "-f",
                "-",
            ],
            input=json.dumps(document).encode(),
            pass_fds=(fd, cache_fd),
            env={"HOME": str(cache), "TMPDIR": str(cache), "KUBECTL_KUBERC": "false"},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=30,
        )
    print(f"Configured {NAMESPACE}/{SECRET}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ram-root", type=Path, default=Path("/dev/shm"))
    args = parser.parse_args()
    try:
        bootstrap.harden()
        os.umask(0o077)
        install_token(args.ram_root)
    except bootstrap.PreflightError as exc:
        print(f"Trust cert-manager preflight failed: {exc}", file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        print(
            "Could not configure the Trust cert-manager DNS token. "
            "Check the wrapped record, Trust access and cert-manager namespace.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
