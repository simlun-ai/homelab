# Deliver certificates from Trust to Backup

Trust [cert-manager](trust-cert-manager.md) issues the public certificates
for Garage and Headlamp. External Secrets Operator (ESO) on Trust publishes
each key pair to OpenBao KV v2. Backup ESO reads both fields from the same
revision into a local Secret. Traefik serves it on `10.10.0.210:443`.

## Check publication on Trust

After the [Trust workload apply](trust-workloads.md#plan-and-apply), allow
time for DNS-01 issuance. In a [Trust admin shell](trust.md#open-an-admin-shell),
check both publishers without printing Secret values.

```zsh
for publisher in cert-backup-garage cert-backup-headlamp
do
  kubectl -n "$publisher" get certificates.cert-manager.io,secretstores.external-secrets.io,pushsecrets.external-secrets.io
done
```

The [Trust workload suite](trust.md#smoke-test-the-running-installation)
requires a ready production Certificate, SecretStore and PushSecret and a
successful sync to each OpenBao path. If a PushSecret reports
`could not get source secret`, check whether cert-manager is still creating
`endpoint-tls`. Restore [publisher access](workload-secrets.md#reconcile-reviewed-grants)
if needed. Let cert-manager reissue lost certificates. Seeding skips them.

## Verify both HTTPS certificates

In a [Backup admin shell](backup.md#open-an-admin-shell), check the
[reader grants and sync status](backup.md#troubleshoot-workload-delivery)
if either Secret is missing or stale. Trust's PushSecret and Backup's
ExternalSecret each refresh every five minutes. If a certificate still
shows the previous names, compare the last sync times with issuance.
Check that Backup refreshed after Trust published the new revision.

Compare the certificate Traefik serves for each hostname with the leaf
in its synced Secret. Both Garage hosts use `garage-tls`. Headlamp uses
`headlamp-tls`.
Stop on a chain, hostname or fingerprint mismatch.

```zsh
(
  set -e -o pipefail
  for ingress in garage garage-admin headlamp
  do
    case "$ingress" in
      garage) app=garage host=s3.k8s-aux.simlun.se ;;
      garage-admin) app=garage host=garage.k8s-aux.simlun.se ;;
      headlamp) app=headlamp host=headlamp-backup.k8s-aux.simlun.se ;;
    esac
    kubectl -n "$app" get ingress "$ingress"
    synced=$(kubectl -n "$app" get secret "$app-tls" -o 'jsonpath={.data.tls\.crt}' |
      base64 --decode | openssl x509 -noout -fingerprint -sha256)
    served=$(openssl s_client -connect "$host:443" -servername "$host" \
      -verify_hostname "$host" -verify_return_error </dev/null |
      openssl x509 -noout -fingerprint -sha256)
    printf '%s\nSynced  %s\nServed  %s\n' "$host" "$synced" "$served"
    [[ -n "$synced" && "$synced" == "$served" ]] || exit 1
  done
)
```

## Add a publisher

Use the [Garage declaration](../secrets/openbao/workload-kv/backup/garage/tls.yaml)
as a template for each cross-cluster certificate. Place the file at
`secrets/openbao/workload-kv/<cluster>/<service>/tls.yaml`. Use the
[certificate fields](../secrets/README.md#write-an-openbao-declaration).
All names in `provision.dnsNames` share one certificate.

List [`scripts/trust_certificates.py`](../scripts/trust_certificates.py)
in `usedBy` and add a [declaration comment](../secrets/README.md#link-consumers-to-declarations)
above its publisher loop. The helper supplies the Helm values, OpenBao
bootstrap arguments and Trust smoke checks. Configure the consuming
cluster's [reader grant](../secrets/README.md#openbao-consumer-inventory) separately.

Run `make -C secrets validate` from the repository root. The factory uses
the production ClusterIssuer. Validation rejects other issuers, invalid
paths and duplicate or overlong publisher names. Use lowercase letters,
digits and single hyphens between words for both path segments. Each
namespace, release and role is named `cert-<cluster>-<service>` (at most
53 characters). Each publisher writes only to `workload-kv/<cluster>/<service>/tls`.

The [Trust workload root](../clusters/trust/tofu-workload/certificate-factory.tf)
creates one namespace and Helm release per publisher. For example,
`cert-backup-garage` requests `s3.k8s-aux.simlun.se` and `garage.k8s-aux.simlun.se`
on one certificate. The [Headlamp declaration](../secrets/openbao/workload-kv/backup/headlamp/tls.yaml)
uses `cert-backup-headlamp`. Only cert-manager and ESO handle TLS contents
during publication. OpenTofu manages the resource definitions.

With ESO 2.11.0, use a namespaced `PushSecret` and a `SecretStore` with
`provider.vault` pointed at OpenBao. The native `openBao` provider in
that release supports reads. Enable `checkAndSet.required` on `workload-kv`
and publish the entire Secret to one key.

[Review publishers and reader grants](../docs/installation/03-backup.md#review-backup-reader-access)
before deploying consumers. With OpenBao unsealed, `openbao-secrets-bootstrap`
binds each role to the namespace's `publisher` account and a dedicated
audience. ESO can request tokens for that account. The role allows token
self-lookup and read, create and update on its own TLS data and metadata.

Removing a publisher leaves its KV entry intact. Explicitly retire the
old role, policy and retained entry on removal or rename. Deleting a
Backup ExternalSecret removes its owned Secret.
