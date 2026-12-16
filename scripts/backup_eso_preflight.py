"""Check OpenBao from a disposable Backup pod and inspect public JWT metadata."""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_talos_install as backup
import cluster_clients
from homelab.talos import authority, bootstrap, config, jwt_issuer, maintenance

PROBE = """
import http.client
import json
import socket
import ssl

host = "bao.k8s-aux.simlun.se"
addresses = sorted({entry[4][0] for entry in socket.getaddrinfo(host, 443)})
print("OpenBao DNS", host, addresses, flush=True)
if addresses != ["10.10.0.200"]:
    raise SystemExit("Unexpected OpenBao address")
connection = http.client.HTTPSConnection(host, timeout=10, context=ssl.create_default_context())
connection.request("GET", "/v1/sys/health")
response = connection.getresponse()
print("OpenBao HTTPS health status", response.status, flush=True)
if response.status != 200:
    raise SystemExit("OpenBao health check failed")
health = json.load(response)
if health.get("initialized") is not True or health.get("sealed") is not False:
    raise SystemExit("OpenBao is not initialized and unsealed")
print("PASS: OpenBao reachable and unsealed")
"""


def probe_pod(name: str, image: str) -> bytes:
    return json.dumps(
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": name, "namespace": "default"},
            "spec": {
                "automountServiceAccountToken": False,
                "restartPolicy": "Never",
                "activeDeadlineSeconds": 90,
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": 65534,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "containers": [
                    {
                        "name": "probe",
                        "image": image,
                        "command": ["python3", "-IBc", PROBE],
                        "securityContext": {
                            "allowPrivilegeEscalation": False,
                            "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]},
                        },
                    }
                ],
            },
        }
    ).encode()


def client(kubectl: str, fd: int) -> Callable[..., bytes]:
    def kub(*args: str, payload: bytes | None = None) -> bytes:
        return subprocess.check_output(
            [kubectl, "--kubeconfig", f"/proc/self/fd/{fd}", "-n", "default", *args],
            input=payload,
            pass_fds=(fd,),
            timeout=110,
        )

    return kub


def check(kubectl: str, fd: int, image: str) -> None:
    kub = client(kubectl, fd)
    name = "eso-preflight-" + uuid4().hex[:12]
    print(f"Creating temporary pod default/{name}", flush=True)
    kub("create", "-f", "-", payload=probe_pod(name, image))
    try:
        try:
            kub(
                "wait",
                "--for=jsonpath={.status.containerStatuses[0].state.terminated.exitCode}",
                "--timeout=100s",
                f"pod/{name}",
            )
            logs = kub("logs", name)
            print(logs.decode(), end="", flush=True)
            if not logs.rstrip().endswith(b"PASS: OpenBao reachable and unsealed"):
                raise ValueError("OpenBao probe did not complete successfully")
        except (ValueError, subprocess.SubprocessError):
            print(kub("get", "pod", name).decode(), flush=True)
            raise
    finally:
        kub("delete", "pod", name, "--ignore-not-found", "--timeout=30s")

    issuer, uri, keys = jwt_issuer.discover(lambda path: kub("get", "--raw=" + path))
    print("Service account issuer", issuer)
    print("Advertised JWKS URI", uri)
    for key in keys:
        print(
            "Public signing key",
            *(authority.field(key, k) for k in ("kid", "kty", "alg")),
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ram-root", type=Path, required=True)
    parser.add_argument("--enroll-issuer", action="store_true")
    args = parser.parse_args()
    try:
        bootstrap.harden()
        kubectl = bootstrap.executable(backup.SCOPE / "bin/kubectl", "kubectl")
        with config.memory_file(
            cluster_clients.get_kubeconfig("backup", args.ram_root)
        ) as fd:
            if args.enroll_issuer:
                kub = client(kubectl, fd)
                destination = backup.SCOPE / "openbao/jwt-issuer.json"
                content = jwt_issuer.enroll(
                    destination,
                    f"https://{backup.NODE}:6443",
                    lambda path: kub("get", "--raw=" + path),
                )
                print(f"Review public issuer record in {destination}")
                print(content, end="")
            else:
                check(kubectl, fd, maintenance.python_image(backup.SCOPE))
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
        print(
            "Backup ESO issuer or connectivity check failed. Check the last stage above.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
