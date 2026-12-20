# Trust cert-manager and ACME

Trust's infrastructure OpenTofu root installs cert-manager and owns the
shared `letsencrypt-staging` and `letsencrypt-production` ClusterIssuers.
Each issuer has its own ACME account Secret. The Cloudflare solver handles
names in the public `simlun.se` zone. The operator verified deployment and
staging issuance. Trust also issued production certificates for
[OpenBao](trust-openbao.md) and [Garage](#first-production-publication).

The [shared chart pin](../../clusters/common/helm/pins/cert-manager.json) records the
upstream cert-manager version and its OCI manifest digest at
`oci://quay.io/jetstack/charts/cert-manager`. The runner fetches the manifest
by digest and verifies both the manifest and chart layer before handing
the verified archive to OpenTofu. [Backup](03-backup.md#install-and-verify-backup-cert-manager)
uses its own values for internal certificates. The Cloudflare token and
ACME issuer steps below apply only to Trust.

## Prepare the wrapped token

In Cloudflare, create a dedicated API token named
`homelab-trust-cert-manager-dns` with **Zone → DNS → Edit** and
**Zone → Zone → Read**. Under **Zone Resources**, include only the specific
zone `simlun.se`. These permissions allow DNS edits throughout that zone.
Certbot on `ups-aux` retains its separate token and owns the
`_acme-challenge.kms.k8s-aux.simlun.se` challenge.

On the operator workstation, follow the
[OpenTofu bootstrap runbook](../../runbooks/trust-opentofu-bootstrap.md)
to prepare the tools and the encrypted state checkout. From the homelab
root, check out the private records branch and wrap the token at the hidden
prompt. The wrapper verifies the record before publication.

```sh
git submodule update --init -- secrets/wrapped &&
  git -C secrets/wrapped fetch origin &&
  git -C secrets/wrapped switch main &&
  git -C secrets/wrapped pull --ff-only origin main &&
  "${HOMELAB_VENV:-$HOME/.local/share/homelab/venvs/homelab}/bin/homelab-wrap" \
    --key-id homelab/v1/trust/cert-manager/dns-api/cloudflare/r1 \
    --root-key golden-1 \
    --output secrets/wrapped/trust-cert-manager-cloudflare.json
```

Commit and push the wrapped record in the private submodule, then update the
parent pointer using the [submodule workflow](../security/encrypted-record-storage.md#checkout-and-updates).

```sh
git -C secrets/wrapped add -- trust-cert-manager-cloudflare.json &&
  git -C secrets/wrapped commit --only -m "Store wrapped Trust cert-manager DNS token" \
    -- trust-cert-manager-cloudflare.json &&
  git -C secrets/wrapped push origin main
```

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

The token is a sensitive value in the AES-GCM-encrypted infrastructure
state. Follow the [state publication procedure](../../runbooks/trust-opentofu-bootstrap.md#3-validate-plan-and-install)
and commit only the encrypted state in the private state checkout.
Avoid decrypted state output and provider trace logging. The Kubernetes
Secret is subject to the cluster's Secret access and storage controls.
For rotation, wrap the replacement under the same key ID to a new local
ciphertext filename, then replace the current record with the verified
ciphertext. Commit the replacement and update the parent pointer, apply,
verify issuance and revoke the previous Cloudflare token. Previous encrypted
Git state revisions can still contain the previous token.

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
was pushed. The [OpenBao installation](trust-openbao.md) verified
production issuance.

## Cross-cluster certificate delivery

The [certificate factory](../clusters.md#certificate-factory) publishes
selected cert-manager TLS Secrets to OpenBao through namespaced ESO
`PushSecret` resources. With ESO 2.11.0, use a `SecretStore` with
`provider.vault` pointed at OpenBao. The native `openBao` provider in that
release supports reads. Enable `checkAndSet.required` for the `workload-kv`
mount. Publish the entire Secret to one KV key so both TLS fields are written
together. Give each publisher its own Kubernetes auth role, token self-lookup,
and access to that key's data and metadata paths.

On 2026-11-28, the operator verified that ESO published a Let's Encrypt
staging certificate to OpenBao KV version 1. Adding a DNS name prompted
cert-manager to issue revision 2, and ESO advanced the same OpenBao entry
to KV version 2. The temporary namespace, KV entry, publisher role, and
policy were removed after verification. Namespaced PushSecret processing
is enabled in the Trust workload release.

Backup's [Garage ExternalSecret](03-backup.md#configure-the-garage-reader-identity)
reported a successful initial sync. On 2026-12-19 the operator
[verified the same leaf certificate at Traefik](03-backup.md#garage-https-results).
If the served certificate is stale, repeat the [endpoint check](03-backup.md#verify-garage-https).

## Publish the Garage certificate

Use the [Garage declaration](../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
as a template for each cross-cluster certificate. Place the file at
`secrets/openbao/workload-kv/<cluster>/<service>/tls.yaml`. Set
`provision.method` to `certificate`, `provision.issuer` to `letsencrypt-production`
and `recovery.method` to `reissue`. All names in `provision.dnsNames`
share one certificate.

List [`scripts/trust_certificates.py`](../../scripts/trust_certificates.py)
in `usedBy` and add a [declaration comment](../layout.md#link-consumers-to-declarations)
above its publisher loop. The helper supplies the Helm values, OpenBao
bootstrap arguments and Trust smoke checks. Configure the consuming
cluster's [reader grant](../layout.md#openbao-consumer-inventory) separately.

Run `make -C secrets validate` from the repository root. The factory uses
the production ClusterIssuer. Validation rejects other issuers, invalid
paths and duplicate or overlong publisher names. Use lowercase letters,
digits and single hyphens between words for both path segments. Each
namespace, release and role is named `cert-<cluster>-<service>` (at most
53 characters). Each publisher writes only to `workload-kv/<cluster>/<service>/tls`.
Renaming or removing an entry requires explicit cleanup of the previous role,
policy and retained KV entry.

The [Trust workload root](../../clusters/trust/tofu-workload/certificate-factory.tf)
creates a namespace and a local Helm release for each publisher. For Garage,
both are named `cert-backup-garage`. The production issuer requests
`s3.k8s-aux.simlun.se`. Only cert-manager and ESO handle the TLS contents
during publication. OpenTofu manages the resource definitions.

The inventory migration left the Garage publisher unchanged. The
[Backup Headlamp declaration](../../secrets/openbao/workload-kv/backup/headlamp/tls.yaml)
uses a separate namespace and release named `cert-backup-headlamp`.
On 2026-12-19, [Trust verified both publishers](03-backup.md#publisher-and-reader-verification)
and the Headlamp certificate was present in OpenBao.

For a new publisher, follow the original Garage rollout procedure.

1. With the single-writer state checkout current, run
   `make -C clusters/trust tofu-workload-plan`. For the first Garage rollout,
   expect just the namespace and Helm release to be added.
2. With OpenBao unsealed, run `make -C clusters/trust openbao-secrets-bootstrap`.
   This reconciles the existing workload policies and binds the new role
   to the namespace's `publisher` account and a dedicated audience. ESO can
   request tokens for that account. The role allows token self-lookup and
   read, create and update on only the Garage TLS data and metadata.
3. Run `make -C clusters/trust tofu-workload-apply`, review the fresh plan,
   then verify and publish encrypted `trust-workload.tfstate` following the
   [Trust workload procedure](trust-openbao.md).
4. Allow time for DNS-01 issuance and ESO reconciliation, then run
   `make -C clusters/trust smoke-test-workload`. The Garage check requires a ready
   production Certificate, SecretStore and PushSecret, with ESO reporting
   `backup/garage/tls` synced to the OpenBao store. It reads no Secret values.

ESO checks every five minutes and writes both TLS fields together under
`workload-kv/backup/garage/tls`. Removing the publisher leaves the KV entry
in place. Retire the entry and access explicitly when decommissioning.
Verify the [served chain](03-backup.md#verify-garage-https) through Backup's Ingress.

### First production publication

On 2026-12-13 Let's Encrypt verified `s3.k8s-aux.simlun.se` via DNS-01.
The first smoke checks ran during issuance and reconciliation. The
PushSecret initially reported `could not get source secret` while cert-manager
was creating `endpoint-tls`. ESO reported `Ready=True` and `Synced` for
`backup/garage/tls` 2 minutes and 7 seconds after PushSecret creation.
All 24 Trust checks then passed without a reapply.

## OpenBao network prerequisites

OpenBao's future workload root will own its `Certificate` for
`bao.k8s-aux.simlun.se` and use `letsencrypt-production`. MetalLB reserves
`10.10.0.200` for the OpenBao HTTPS Service. See the
[MetalLB runbook](trust-metallb.md#use-the-address-when-deploying-openbao)
for the UniFi A record and client access checks.
