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

## Deliver the DNS token

**Existing Trust installation.** Complete the [ownership transfer](../.worklog/doing/review-tofu-secret-handling.md#next-step)
before rotating the token. Older encrypted infrastructure state revisions
still contain the original token. Protect access to that history.

On first install or a rebuild, wait for the [infrastructure apply](opentofu.md#trust-infrastructure)
to create the `cert-manager` namespace. From the repository root in a
[Trust admin shell](trust.md#open-an-admin-shell), run this once before
requesting certificates and again whenever the wrapped token changes.

```zsh
make -C clusters/trust cert-manager-dns-token
```

Touch the YubiKey to recover the wrapped token. The [helper](../scripts/trust_cert_manager.py)
streams it to the pinned kubectl and takes ownership of the `api-token`
field through server-side apply. Expect
`Configured cert-manager/trust-cert-manager-cloudflare.` Verify issuance
below. Routine infrastructure plans and applies need only the Secret name.

## Rotate the DNS token

Create a separate token with the [same zone and permissions](#prepare-the-wrapped-token).
Keep the old token valid and its wrapped record available for rollback.
From the homelab root, [update the private checkout](../docs/security/encrypted-record-storage.md#checkout-and-updates)
and confirm the current record is committed. If the HSM pin changed,
[refresh the workstation tools](../README.md#workstation-python) with
`make python-tools` before rotating.

```zsh
"${HOMELAB_VENV:-$HOME/.local/share/homelab/venvs/homelab}/bin/homelab-wrap" \
  --key-id homelab/v1/trust/cert-manager/dns-api/cloudflare/r1 \
  --root-key golden-1 \
  --rotate secrets/wrapped/trust-cert-manager-cloudflare.json
```

Touch the YubiKey when prompted to authenticate the current record.
Enter the new token twice at the hidden prompts, then touch twice more
to wrap and verify it. `--rotate` replaces the file atomically and increments
the [record revision](../docs/security/security.md#updates-rotation-and-recovery)
while keeping the `r1` wrapping generation.

After the command succeeds, [deliver the token](#deliver-the-dns-token)
and [verify staging DNS-01](#verify-staging-dns-01).
If verification fails, restore the previous wrapped record and deliver it
again. On success, push the wrapped record and update the parent pin as
above before revoking the old token. Rotation needs no OpenTofu apply.

## Verify staging DNS-01

The Trust infrastructure smoke test checks that the DNS token field is
populated and both issuers are ready. To prove the DNS solver works, request a
staging certificate from a [Trust admin shell](trust.md#open-an-admin-shell).
Use the generated namespace as a fresh hostname label so an earlier
authorization cannot satisfy the test.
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
  kubectl -n "$ns" create -f - <<YAML || exit 1
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: dns01-check
spec:
  secretName: dns01-check-tls
  dnsNames: [${ns}.k8s-aux.simlun.se]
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
