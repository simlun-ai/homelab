# Trust cert-manager rollout

Archived on 2026-12-20 from the [runbook at `f79956c`](https://github.com/simlun-ai/homelab/blob/f79956ca9219249750bc6aea29d2876f0c8d4757/docs/installation/trust-cert-manager.md).
These excerpts describe the incremental rollout.

## Review and apply Trust infrastructure

```sh
make -C clusters/trust tofu-plan
```

On the existing Trust installation, expect four additions if this is the
first cert-manager install. Review the namespace, cert-manager release,
Cloudflare token Secret, and Trust ACME issuer release. The existing
LocalPV resources should stay as they are.

```sh
make -C clusters/trust tofu-apply
```

Plan and apply each prompt for the wrapped state key, the Trust Talos
identity, and the cert-manager token. The runner supplies the token in the
OpenTofu process environment for that invocation. Review the apply plan and
approve it at the prompt. The same apply writes the token to the
`trust-cert-manager-cloudflare` Kubernetes Secret in `cert-manager` and
installs the issuers after cert-manager's CRDs and webhook are ready.

## Verify staging DNS-01

Use the operator workstation and a connected YubiKey. The following command
waits for both issuers to register, requests a temporary staging certificate,
and removes its namespace and TLS Secret on exit. A public A record and
inbound HTTP access are unnecessary for the DNS-01 test.

```sh
make -C clusters/trust check-tools &&
make python <<'PYTHON'
import json
import secrets as random
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import cluster_clients
from homelab.talos import bootstrap, config

bootstrap.harden()
ram_root = Path("/dev/shm")
kubeconfig = cluster_clients.get_kubeconfig("trust", ram_root)
kubectl = str(cluster_clients.CLUSTERS / "trust/bin/kubectl")
namespace = "trust-acme-check-" + random.token_hex(4)

with config.memory_file(kubeconfig) as fd:
    def kub(*args, **kwargs):
        return subprocess.run(
            [kubectl, "--kubeconfig", f"/proc/self/fd/{fd}",
             "--request-timeout=330s", *args],
            pass_fds=(fd,), check=True, **kwargs,
        )

    kub("wait", "--for=condition=Ready", "--timeout=120s",
        "clusterissuer/letsencrypt-staging", "clusterissuer/letsencrypt-production")
    kub("create", "namespace", namespace)
    try:
        certificate = {
            "apiVersion": "cert-manager.io/v1",
            "kind": "Certificate",
            "metadata": {"name": "dns01-check"},
            "spec": {
                "secretName": "dns01-check-tls",
                "dnsNames": ["trust-acme-check.k8s-aux.simlun.se"],
                "issuerRef": {"kind": "ClusterIssuer", "name": "letsencrypt-staging"},
            },
        }
        kub("-n", namespace, "create", "-f", "-", input=json.dumps(certificate), text=True)
        kub("-n", namespace, "wait", "--for=condition=Ready", "--timeout=300s",
            "certificate/dns01-check")
        print("PASS: Let's Encrypt staging issued the DNS-01 certificate.", flush=True)
    except subprocess.CalledProcessError:
        try:
            kub("-n", namespace, "get", "certificate,certificaterequest,order,challenge")
        except subprocess.CalledProcessError:
            pass
        raise
    finally:
        kub("delete", "namespace", namespace, "--timeout=90s")
PYTHON
```

A Ready ClusterIssuer confirms ACME account registration. The Ready staging
Certificate confirms the DNS-01 workflow. The operator observed both issuers
ready, a successful staging issuance, and deletion of the test namespace.
A fresh OpenTofu plan reported no changes, and the updated encrypted state
was pushed. The [OpenBao installation](../../../../docs/installation/trust-openbao.md) verified
production issuance.
