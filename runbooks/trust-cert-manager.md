# Trust cert-manager and ACME

Trust's infrastructure OpenTofu root installs cert-manager and owns the
shared `letsencrypt-staging` and `letsencrypt-production` ClusterIssuers.
Each issuer has its own ACME account Secret. The Cloudflare solver handles
names in the public `simlun.se` zone.

The [shared chart pin](../clusters/common/helm/pins/cert-manager.json) records the
upstream cert-manager version and its OCI manifest digest at
`oci://quay.io/jetstack/charts/cert-manager`. The runner fetches the manifest
by digest and verifies both the manifest and chart layer before handing
the verified archive to OpenTofu. [Backup](../docs/installation/03-backup.md#plan-and-apply-backup-infrastructure)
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

After [workstation setup](../README.md#workstation-setup),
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
parent pointer using the [submodule workflow](../docs/security/encrypted-record-storage.md#checkout-and-updates).

```zsh
git -C secrets/wrapped add -- trust-cert-manager-cloudflare.json &&
  git -C secrets/wrapped commit --only -m "Store wrapped Trust cert-manager DNS token" \
    -- trust-cert-manager-cloudflare.json &&
  git -C secrets/wrapped push origin main
```

The [infrastructure apply](opentofu.md#trust-infrastructure)
receives the token in its process environment and writes it to the
`trust-cert-manager-cloudflare` Secret in `cert-manager`. Protect access
to that Secret and to encrypted state, including older revisions.

**Ownership transfer pending.** OpenTofu still manages this Secret. Wait
for the [state migration](../.worklog/doing/review-tofu-secret-handling.md)
before using `make -C clusters/trust cert-manager-dns-token`. The
[helper](../scripts/trust_cert_manager.py) takes ownership of the
`api-token` field through server-side apply. An infrastructure apply
could overwrite that field while the Secret remains in state.

**Rotation.** Wrap the replacement under the same key ID to a new local
ciphertext filename. Replace the current file with the verified ciphertext,
push the record and parent pin, then apply, verify staging issuance and
publish state before revoking the old token.

## Verify staging DNS-01

The Trust infrastructure smoke test checks that the DNS token field is
populated and both issuers are ready. To prove the DNS solver works, request a
staging certificate from a [Trust admin shell](trust.md#open-an-admin-shell).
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
only that test namespace.

For the OpenBao listener, [check MetalLB and DNS](trust-openbao-network.md#metallb-and-dns).
For services outside Trust, [verify certificate delivery](certificate-delivery.md).
