# Public secret inventory

The [manifest](manifest.json) lists directly wrapped records. The
[OpenBao declarations](openbao/) describe how to provision and recover
each KV entry or Transit key and which files use it. Keep secret values,
verifiers and tokens out of both.

See [YubiKey use and recovery](yubikey.md) for what needs a touch,
what depends on OpenBao and what to preserve before rebuilding Trust.

Run the [commands](Makefile) from the repository root after
[workstation setup](../README.md#workstation-setup). For inventory work
alone, `make -C secrets tools` installs the shared Python environment and
`htpasswd` from `apache2-utils`. Only `seed` needs `htpasswd`.

| Offline command | Result |
| --- | --- |
| `make -C secrets list` | Store, identifier or path, provisioning method and recovery method for each entry. |
| `make -C secrets list VERBOSE=1` | Also show each OpenBao description and the files in `usedBy`. |
| `make -C secrets validate` | Check edits and report counts or a diagnostic. |

All three commands [validate](../scripts/homelab/secret_inventory.py) the
whole inventory before printing results. They check wrapped identifiers and
filenames, declaration paths, provisioning and recovery methods, dependencies,
ownership, reader grants and links in both directions. They need no YubiKey
or private checkout and cannot confirm that a secret exists in either store.

Give each secret one owner. For a [wrapped identifier](../docs/security/yubikey.md#identifier-and-challenge-format),
the validator checks for a verbatim match in KV, then removes
`homelab/v1/` and the final `/rN` generation. It rejects the same path
in OpenBao, with or without the `workload-kv/` prefix.
A wrapped `<scope>/transit/<key>` also conflicts with the
mount-wide `transit/<key>`. This compares names only. It cannot detect
identical values stored under unrelated names.

## Write an OpenBao declaration

Declare `<mount>/<path>` in `secrets/openbao/<mount>/<path>.yaml`.
For KV, use `workload-kv/<cluster>/<path>`. The [client](../scripts/homelab/openbao.py)
adds the KV v2 API segments `data` and `metadata`.

Use exactly four top-level fields. Give the entry a nonempty `description`,
choose the matching `provision` and `recovery` mappings below and [link
its consumers](#link-consumers-to-declarations) in a nonempty `usedBy`
list. The loader rejects duplicate keys, explicit YAML tags and extra fields.

| `provision.method` | Other fields in `provision` | `recovery.method` | Example |
| --- | --- | --- | --- |
| `generate` | `bytes` (positive count of random bytes) and `format` (unpadded `base64url` or lowercase `hex`) | `snapshot` | [Zot password](openbao/workload-kv/trust/zot/publisher-password.yaml) |
| `derive` | `algorithm: htpasswd-bcrypt`, `source`, `username` and integer `cost` from 4 to 17 | `rederive` | [Zot verifier](openbao/workload-kv/trust/zot/publisher-verifier.yaml) |
| `certificate` | `issuer: letsencrypt-production` and a list of distinct `dnsNames` | `reissue` | [Garage TLS](openbao/workload-kv/backup/garage/tls.yaml) |
| `transit` | `type: aes256-gcm96` | `snapshot` with `recovery.requiredVersions` | [Backup KMS](openbao/transit/talos-backup.yaml) |

### Derived verifiers

Set `source` to the generated password's mount-relative path, for example
`trust/zot/publisher-password`. List the verifier file in the password's
`usedBy` and put the declaration comment immediately above `source`.
To fit bcrypt's 72-byte limit, generate at most 54 random bytes for
`base64url` or 36 for `hex`. Read the password from the KV property
`value` and the verifier from `htpasswd`.

### Certificates

For `workload-kv/backup/garage/tls`, `usedBy` lists the
[publisher](../scripts/trust_certificates.py), reader inventory, delivery
template and [Ingress](../clusters/backup/helm/charts/garage/templates/ingress.yaml).
The loader derives the [publisher name](../docs/installation/trust-cert-manager.md#publish-the-garage-certificate)
and KV key from the path. OpenTofu writes only DNS names and mount-relative
keys to `certificate-publishers.generated.json` in the temporary Trust
workload directory.

### Transit keys

In [Trust's Talos KMS registry](../clusters/trust/tofu-workload/talos-kms.json),
set `declaredIn` to `secrets/openbao/transit/talos-<cluster>.yaml`. List
the registry in the declaration's `usedBy`. Keep the adapter image, hostname
and nodes in the registry.

List every version needed to unlock existing disks in `recovery.requiredVersions`.
Use a nonempty list of distinct positive integers. Each key and required
version needs a [manifest reservation](yubikey.md#transit-recovery-checks).
The [restore helper](../scripts/trust_openbao_restore.py) verifies restored
keys against [saved test ciphertexts](../docs/installation/trust-talos-kms.md#preserve-transit-recovery-checks).

The [KMS helper](../scripts/trust_openbao_kms.py) creates a key only with
`openbao-kms-create` during [first enrollment](../docs/installation/trust-talos-kms.md#first-enrollment-only).
Neither `seed` nor
[`openbao-kms-auth`](../docs/installation/trust-talos-kms.md#configure-adapter-access)
writes to Transit.

## Link consumers to declarations

List each file that uses the secret once in `usedBy`, relative to the
repository root. Include the current producer configuration and any
declaration that derives a value from the secret. In the consumer, put
a standalone comment immediately above each use, as in the
[Garage ExternalSecret](../clusters/backup/helm/charts/garage/templates/tls.yaml).

```yaml
# OpenBao declaration: secrets/openbao/workload-kv/backup/garage/tls.yaml
key: backup/garage/tls
```

In JSON, add `declaredIn` alongside the reference. The [validator](../scripts/homelab/secret_references.py)
scans public Python, shell, Terraform, Helm, YAML and JSON sources under
`clusters/`, `scripts/` and `support/`, plus the declarations themselves.
It checks file-level links, including references missing from `usedBy`.
It cannot infer an unmarked use in arbitrary code. OpenTofu staging
removes the reserved comment lines from Helm YAML and templates and
omits `declaredIn` from KMS values so the links leave release inputs unchanged.
Trust also removes these lines before sending bootstrap policies to OpenBao.

## OpenBao consumer inventory

Each consuming cluster owns `clusters/<cluster>/openbao/consumers.json`. List that
file in `usedBy` for every declaration it references. Each consumer needs
a `namespace`, a cluster-unique `name` and a nonempty `read` list.
Pair each literal KV path under the cluster's prefix with its declaration,
as in [Backup's inventory](../clusters/backup/openbao/consumers.json).

```json
{
  "path": "backup/garage/tls",
  "declaredIn": "secrets/openbao/workload-kv/backup/garage/tls.yaml"
}
```

Only `path` determines the read grant. The [loader](../scripts/homelab/openbao_consumers.py)
derives the cluster from the directory and rejects mismatched links.
Neither `declaredIn` nor `usedBy` grants access.

The name identifies both the OpenBao role and namespaced SecretStore.
The service account adds `-reader` to that name. The JWT mount is
`<cluster>-eso`, and the policy and audience are `<cluster>-eso-<name>`.
The [shared reader chart](../clusters/common/helm/charts/openbao-readers/)
groups readers in one release per namespace. Each reader gets a service
account, scoped token request permissions and a JWT-backed SecretStore.
The workload root declares
[namespaces separately](../clusters/backup/tofu-workload/namespaces.tf)
so removing the last grant leaves the workload namespace in place.
The workload owns its ExternalSecret and how it maps fields into the
destination Secret. Certificate publication grants no implicit read access.

## After editing

Run `make -C secrets list VERBOSE=1` and review the reader grants.
Trust's workload bootstrap uses the inventory to configure publisher grants
and [operator policies](../docs/installation/trust-workload-secrets.md#inventory-policies).
Follow [Check and seed](../docs/installation/trust-workload-secrets.md#check-and-seed)
to check live metadata and create missing generated or derived KV entries.
Editing a declaration alone cannot
[rotate an existing password](../docs/installation/trust-workload-secrets.md#rotate-workload-credentials).

The [credential commands](../scripts/trust_openbao_credentials.py) share
[YubiKey authorization](../scripts/trust_openbao.py) with
[`check` and `seed`](../scripts/openbao_secrets.py). They stream the
[Zot publisher password](../docs/installation/trust-zot.md#publish-the-first-image)
or an [OpenBao UI token](../docs/installation/trust-openbao-network.md#sign-in-to-the-web-ui)
to a pipe. The [inventory helper](../scripts/homelab/openbao_inventory.py)
validates the password against its declaration. UI access is independent
of the inventory.
