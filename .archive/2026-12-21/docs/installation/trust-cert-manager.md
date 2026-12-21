# Trust cert-manager and ACME

Trust's infrastructure OpenTofu root installs cert-manager and owns the
shared `letsencrypt-staging` and `letsencrypt-production` ClusterIssuers.
Each issuer has its own ACME account Secret. The Cloudflare solver handles
names in the public `simlun.se` zone. The operator verified deployment and
staging issuance. Trust also issued production certificates for
[OpenBao](trust-openbao.md) and [Garage](#first-production-publication).

The [shared chart pin](../../../../clusters/common/helm/pins/cert-manager.json) records the
upstream cert-manager version and its OCI manifest digest at
`oci://quay.io/jetstack/charts/cert-manager`. The runner fetches the manifest
by digest and verifies both the manifest and chart layer before handing
the verified archive to OpenTofu. [Backup](03-backup.md#plan-and-apply-backup-infrastructure)
uses its own values for internal certificates. The Cloudflare token and
ACME issuer steps below apply only to Trust.

## Prepare the wrapped token

Reuse `secrets/wrapped/trust-cert-manager-cloudflare.json` if enrolled.
For first enrollment, create a dedicated Cloudflare API token named
`homelab-trust-cert-manager-dns` with **Zone → DNS → Edit** and
**Zone → Zone → Read**. Under **Zone Resources**, include only the specific
zone `simlun.se`. These permissions allow DNS edits throughout that zone.
Certbot on `ups-aux` retains its separate token and owns the
`_acme-challenge.kms.k8s-aux.simlun.se` challenge.

After [workstation setup](../../runbooks/trust-opentofu-bootstrap.md#1-prepare-tools-and-the-state-checkout),
run from the homelab root. Enter the token at the hidden prompt. The
wrapper verifies the record before publication.

```zsh
git -C secrets/wrapped fetch origin &&
  git -C secrets/wrapped switch main &&
  git -C secrets/wrapped pull --ff-only origin main &&
  "${HOMELAB_VENV:-$HOME/.local/share/homelab/venvs/homelab}/bin/homelab-wrap" \
    --key-id homelab/v1/trust/cert-manager/dns-api/cloudflare/r1 \
    --root-key golden-1 \
    --output secrets/wrapped/trust-cert-manager-cloudflare.json
```

Commit and push the wrapped record in the private submodule, then update the
parent pointer using the [submodule workflow](../../../../docs/security/encrypted-record-storage.md#checkout-and-updates).

```zsh
git -C secrets/wrapped add -- trust-cert-manager-cloudflare.json &&
  git -C secrets/wrapped commit --only -m "Store wrapped Trust cert-manager DNS token" \
    -- trust-cert-manager-cloudflare.json &&
  git -C secrets/wrapped push origin main
```

The [infrastructure apply](../../runbooks/trust-opentofu-bootstrap.md#3-validate-plan-and-install)
receives the token in its process environment and writes it to the
`trust-cert-manager-cloudflare` Secret in `cert-manager`. Protect access
to that Secret and to encrypted state, including older revisions.

**Rotation.** Wrap the replacement under the same key ID to a new local
ciphertext filename. Replace the current file with the verified ciphertext,
push the record and parent pin, then apply, verify staging issuance and
publish state before revoking the old token.

## Verify staging DNS-01

Both issuers must register. To prove the DNS solver works, request a
staging certificate from a [Trust admin shell](02-trust.md#open-an-admin-shell).
No public A record or inbound HTTP access is required.

```zsh
(
  kubectl wait --for=condition=Ready --timeout=120s \
    clusterissuer/letsencrypt-staging clusterissuer/letsencrypt-production || exit 1
  ns=$(kubectl create -f - -o jsonpath='{.metadata.name}' <<'YAML'
apiVersion: v1
kind: Namespace
metadata:
  generateName: trust-acme-check-
YAML
  ) || exit 1
  [[ "$ns" == trust-acme-check-?* ]] || exit 1
  trap 'kubectl delete namespace "$ns" --timeout=90s || exit 1' EXIT
  echo "Testing DNS-01 in $ns"
  kubectl -n "$ns" create -f - <<'YAML' || exit 1
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: dns01-check
spec:
  secretName: dns01-check-tls
  dnsNames: [trust-acme-check.k8s-aux.simlun.se]
  issuerRef: {kind: ClusterIssuer, name: letsencrypt-staging}
YAML
  kubectl -n "$ns" wait --for=condition=Ready --timeout=300s certificate/dns01-check || {
    kubectl -n "$ns" get certificate,certificaterequest,order,challenge
    exit 1
  }
)
```

Expect a Ready Certificate followed by deletion of the generated namespace
and TLS Secret. If interrupted, check for the printed namespace and remove
only that test namespace. Staging issuance and [OpenBao production issuance](trust-openbao.md)
have both passed.

## Cross-cluster certificate delivery

The [certificate factory](../../../../docs/clusters.md#certificate-factory) publishes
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

Backup's [Garage ExternalSecret](03-backup.md#publisher-and-reader-verification)
reported a successful initial sync. On 2026-12-19 the operator
[verified the same leaf certificate at Traefik](03-backup.md#garage-https-results).
If the served certificate is stale, repeat the [endpoint check](03-backup.md#verify-both-https-certificates).

## Publish the Garage certificate

Use the [Garage declaration](../../../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
as a template for each cross-cluster certificate. Place the file at
`secrets/openbao/workload-kv/<cluster>/<service>/tls.yaml`. Use the
[certificate fields](../../../../secrets/README.md#write-an-openbao-declaration).
All names in `provision.dnsNames` share one certificate.

List [`scripts/trust_certificates.py`](../../../../scripts/trust_certificates.py)
in `usedBy` and add a [declaration comment](../../../../secrets/README.md#link-consumers-to-declarations)
above its publisher loop. The helper supplies the Helm values, OpenBao
bootstrap arguments and Trust smoke checks. Configure the consuming
cluster's [reader grant](../../../../secrets/README.md#openbao-consumer-inventory) separately.

Run `make -C secrets validate` from the repository root. The factory uses
the production ClusterIssuer. Validation rejects other issuers, invalid
paths and duplicate or overlong publisher names. Use lowercase letters,
digits and single hyphens between words for both path segments. Each
namespace, release and role is named `cert-<cluster>-<service>` (at most
53 characters). Each publisher writes only to `workload-kv/<cluster>/<service>/tls`.
Renaming or removing an entry requires explicit cleanup of the previous role,
policy and retained KV entry.

The [Trust workload root](../../../../clusters/trust/tofu-workload/certificate-factory.tf)
creates a namespace and a local Helm release for each publisher. For Garage,
both are named `cert-backup-garage`. The production issuer requests
`s3.k8s-aux.simlun.se`. Only cert-manager and ESO handle the TLS contents
during publication. OpenTofu manages the resource definitions.

The inventory migration left the Garage publisher unchanged. The
[Backup Headlamp declaration](../../../../secrets/openbao/workload-kv/backup/headlamp/tls.yaml)
uses a separate namespace and release named `cert-backup-headlamp`.
On 2026-12-19, [Trust verified both publishers](03-backup.md#publisher-and-reader-verification)
and the Headlamp certificate was present in OpenBao.

For Backup, [review both publishers and reader grants](03-backup.md#review-backup-reader-access)
before deploying Garage and Headlamp. Each new publisher adds a namespace
and Helm release to the Trust workload plan. With OpenBao unsealed,
`openbao-secrets-bootstrap` binds each role to the namespace's `publisher`
account and a dedicated audience. ESO can request tokens for that account.
The role allows token self-lookup and read, create and update on only its
own TLS data and metadata.

After the [Trust workload apply](trust-openbao.md#plan-and-apply), wait for DNS-01 issuance. The
[Trust workload checks](03-backup.md#publish-both-certificates-from-trust)
require a ready production Certificate, SecretStore and PushSecret for each
publisher and a successful sync to its OpenBao path. They read no Secret values.

ESO checks every five minutes and writes both TLS fields together under
`workload-kv/backup/garage/tls`. Removing the publisher leaves the KV entry
in place. Retire the entry and access explicitly when decommissioning.
Verify the [served chain](03-backup.md#verify-both-https-certificates) through Backup's Ingress.

### First production publication

On 2026-12-13 Let's Encrypt verified `s3.k8s-aux.simlun.se` via DNS-01.
The first smoke checks ran during issuance and reconciliation. The
PushSecret initially reported `could not get source secret` while cert-manager
was creating `endpoint-tls`. ESO reported `Ready=True` and `Synced` for
`backup/garage/tls` 2 minutes and 7 seconds after PushSecret creation.
All 24 Trust checks then passed without a reapply.

## OpenBao network prerequisites

The OpenBao workload owns its `Certificate` for `bao.k8s-aux.simlun.se`
and uses `letsencrypt-production`. See the
[MetalLB runbook](../../../../runbooks/trust-metallb.md#use-the-address-when-deploying-openbao)
for the UniFi A record and client access checks.
