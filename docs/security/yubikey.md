# YubiKey Credential Catalogue

**Initial setup/wrapping helpers implemented; all four tokens physically verified 2026-11-04.** Coordinator administrator password, shared SSH key and ACME lookups are implemented; actual records require authorized generation with a verified token. The catalogue below records the implementation status of individual lookups.

This document owns the lookup catalogue. Hardware inventory belongs in [inventory.md](../inventory.md#security-keys); golden-key custody, secret handling, and encryption policy belong in [security.md](security.md); recovery requirements belong in [backup-and-restore.md](../backup-and-restore.md).

## Model

The four YubiKeys act as interchangeable mini HSMs, each holding the same 20-byte golden key and requiring touch for HMAC-SHA1 challenge-response. The [approved setup](yubikey-setup.md) selects OTP slot 2 and the existing labels `key0` through `key3`; programming and verification are complete; [step 00](../installation/00-yubikey-setup.md) records acceptance results.

The logical key-value store consists of:

- A public identifier selecting a credential.
- A YubiKey response used to derive its wrapping key.
- An authenticated encrypted record containing the credential.

The token stores the golden key. Credential records follow the [storage policy](encrypted-record-storage.md): the private `homelab-secrets` submodule holds durable bootstrap credentials; recreatable coordinator ACME/TLS state stays on the coordinator. Retrieving a wrapped credential requires both a working token and its encrypted record.

[HMAC-SHA1 challenge-response](https://developers.yubico.com/Developer_Program/Guides/Touch_triggered_OTP.html) accepts challenges up to 64 bytes and returns a deterministic response for the same challenge and secret. It does not itself encrypt or store arbitrary credential values.

## Identifier and challenge format

```text
homelab/v1/<scope>/<purpose>/<resource>/r<generation>
```

| Field | Meaning |
| --- | --- |
| `v1` | Lookup-protocol version. |
| `scope` | Cluster, supporting host, or recovery scope. |
| `purpose` | Distinct use, such as `zfs`, `openbao-unseal`, or `dns-api`. |
| `resource` | Stable resource identifier; may contain multiple path segments. |
| `r<generation>` | Wrapping-key generation, starting at `r1`. |

Identifiers use lowercase ASCII letters, digits, hyphens, and `/`, with nonempty path segments. No whitespace, implicit case conversion, or trailing newline. Preserve identifiers when moving storage or renaming hosts.

V1 challenge construction:

```text
challenge = ASCII(Base64(SHA256(ASCII(identifier))))
```

This produces exactly 44 ASCII bytes using padded standard Base64, with no newline or NUL. Enable variable-length processing (`HMAC_LT64`, `lt64(True)`) on all four tokens. This avoids a [documented firmware 2.2 bug](https://github.com/Yubico/yubico-pam/blob/master/ykpamcfg.c) that returns identical responses for different challenges when the flag is clear. Verify every device against software HMAC before acceptance. This replaces the unused 64-byte hexadecimal challenge definition; credential identifiers retain their `homelab/v1/` namespace.

The raw response feeds HKDF-SHA-256 and AES-256-GCM using the [v1 encrypted-record format](security.md#challenges-derivation-and-wrapped-credentials). That section owns derivation, authenticated metadata, revision/rotation rules, and validation. The initial shared implementation is exercised by [step 00](../installation/00-yubikey-setup.md); coordinator credential and ACME consumers are implemented; remaining consumers and service integrations are pending.

The implemented setup helper reserves `homelab/v1/setup/verification/cross-token/r1` for an in-memory dummy credential under `golden-1`. It is not a production credential or persisted record.

The examples below omit the common `homelab/v1/` prefix.

## Implemented coordinator passwords

Each identifier protects an independently random local `administrator` password:

- `homelab/v1/ups-aux/local-password/administrator/r1`
- `homelab/v1/ups-pi/local-password/administrator/r1`
- `homelab/v1/ups-metal/local-password/administrator/r1`

All use `golden-1`; the [public manifest](../../secrets/manifest.json)
maps them to files. Generation, explicit reveal and SSH delivery are implemented
in the [password runbook](../../runbooks/coordinator-passwords.md). Real records
and hardware verification remain pending. SSH uses the separate repository-owned identity below; future UPS service credentials remain separate.

## Implemented coordinator SSH identity

`homelab/v1/ups-coordinators/ssh-private-key/administrator/r1` under `golden-1`
wraps the single passphrase-less Ed25519 private key shared by all three
coordinators. The [manifest](../../secrets/manifest.json) maps it to
`coordinators-ssh-ed25519.json`; the public half is
`support/ups/coordinator_ed25519.pub`. The workstation loads the private key
directly into its local agent under the [SSH key runbook](../../runbooks/coordinator-ssh-key.md).
The workflow is implemented; actual key files await local token-backed generation.

## Direct YubiKey lookup catalogue

These identifiers cover the credential roles documented here. Entries are proposed unless the consumer is marked implemented.

| Identifier suffix | Protected material | Consumer |
| --- | --- | --- |
| `trust/openbao-unseal/share-1/r1` | OpenBao-generated unseal share; one share, threshold one under the [unseal policy](openbao-unseal.md). | Workstation unseal/restore helper. |
| `trust/kms/<node-id>/r1` | Random 32-byte node KMS key protecting Talos system-volume unlock payloads under the [two-layer design](helper-implementation.md#trust-kms-two-layers). The `trust-cp1` registration and wrapped record are defined in the [KMS contract](trust-bootstrap-kms.md#node-registration-and-records). Enrollment and independent recovery passed on 2026-11-12. | Coordinator bootstrap KMS. |
| `support-aux/dns-api/cloudflare/r1` | Cloudflare API token for Trust KMS DNS-01 under `golden-1`. The manifest reserves `wrapped/ups-aux-cloudflare-dns-api.json`. | [Coordinator ACME workflow](../installation/trust-kms-cloudflare.md) lookup implemented. |
| `support-aux/acme/staging/r1` | Combined disposable Certbot account, TLS key/certificate and renewal state. Coordinator-local `ups-aux-acme-staging.json`; archives stay on the Pi. No private-repository record is required. | Coordinator-local import, recovery/renewal, explicit recreation and recovery/renewal of the replacement verified 2026-11-11. |
| `support-aux/acme/production/r1` | Combined production Certbot account, TLS key/certificate and renewal state under `golden-1`. Coordinator-local `acme-production/ups-aux-acme-production.json`; local archives, no Git copy. Supersedes the proposed separate `support-trust-backup/tls-private-key/kms/r1` and `support-trust-backup/acme-account/kms/r1` lookups. | Production initialization and certificate-reuse recovery verified 2026-11-11. Actual renewal/expiry and listener integration unverified. |
| `recovery/r2/openbao-restore/r1` | Independently recoverable R2 download credentials. | Snapshot restore helper. |
| `recovery/backup-decryption/openbao/r1` | Additional snapshot-decryption material, **if additional encryption is selected**. | Snapshot restore helper. |
| `trust/talos/bootstrap/r1` | Trust Talos bootstrap bundle in `trust-talos-bootstrap.json`. | [Trust bootstrap and administration](../installation/02-trust.md#open-an-admin-shell), implemented and verified. |
| `backup/talos/bootstrap/r1` | Backup Talos bootstrap bundle in `backup-talos-bootstrap.json`. | [Backup bootstrap and administration](../installation/03-backup.md#open-an-admin-shell), implemented and verified. |

One touch recovers the selected cluster's bootstrap bundle for the
[workstation issuer](security.md#talos-administration-credentials). It signs
an eight-hour Talos client, which can fetch an eight-hour
[Kubernetes admin certificate](security.md#kubernetes-admin-certificates).
Neither client needs a separate wrapped record. The proposed
`trust/talos/administration/r1` lookup is unused.

An [interactive admin session](security.md#interactive-admin-sessions)
reuses the client pair for one cluster. Standalone commands recover fresh
credentials per invocation. OpenTofu state keys, ZFS keys and other
wrapped secrets still require their own touches.

KMS authority and coordinator credentials are supplied from the workstation over SSH under the [session policy](coordinator-sessions.md): KMS expires after one hour; DNS, TLS, and ACME plaintext lasts for the coordinator process lifetime.

The selected Shamir seal uses an unseal share, not auto-unseal recovery keys. Recovery administration access is separate and remains TBD in the [unseal policy](openbao-unseal.md).

## Manual ZFS keys

Use one record per ZFS encryption root:

```text
homelab/v1/<scope>/zfs/<node-id>/<pool>/<root-id>/r1
```

`<root-id>` identifies the actual encryption root. Backup's Garage datasets
inherit encryption from `backup-data`. Boundaries for planned pools remain TBD.

| Scope / node | Pool | Lookup suffix |
| --- | --- | --- |
| Trust / `trust-cp1` | [`trust-data` root dataset](../installation/02-trust.md#install-the-trust-zfs-key-on-the-pi) | `trust/zfs/trust-cp1/trust-data/root/r1` |
| Backup / `backup-cp1` | [`backup-data` root dataset](../installation/03-backup.md#install-the-backup-zfs-key) | `backup/zfs/backup-cp1/backup-data/root/r1` |
| Metal / worker1 | `immich` | `metal/zfs/worker1/immich/<root-id>/r1` |
| Metal / worker1 | `photos` | `metal/zfs/worker1/photos/<root-id>/r1` |
| Metal / worker1 | `media` | `metal/zfs/worker1/media/<root-id>/r1` |
| Metal / worker2 | `dump` | `metal/zfs/worker2/dump/<root-id>/r1` |
| Metal / worker2 | `nas` | `metal/zfs/worker2/nas/<root-id>/r1` |
| Metal / worker3 | `bitcoin` | `metal/zfs/worker3/bitcoin/<root-id>/r1` |
| Metal / worker4 | `nvr` | `metal/zfs/worker4/nvr/<root-id>/r1` |
| Legacy / old NAS | Pool name TBD | `legacy/zfs/old-nas/<pool>/<root-id>/r1` |

These records wrap ZFS keys for the manual unlock helper. Pool preparation and repair remain manual.

Pi and Metal `piraeus` storage also require encryption, but their key-delivery scheme is unresolved. Direct YubiKey identifiers must be added if that scheme requires them.

## OpenTofu state keys

The Trust infrastructure pilot uses the directly wrapped 32-byte key
`homelab/v1/trust/opentofu/state/infrastructure/r1` with `golden-1`.
Its record is `secrets/wrapped/trust-opentofu-state-r1.json`. Enroll the
record and verify recovery using the
[Trust OpenTofu runbook](../../runbooks/trust-opentofu-bootstrap.md).

The workload root uses the separately wrapped 32-byte key
`homelab/v1/trust/opentofu/state/workload/r1` with `golden-1`. Its record
is `secrets/wrapped/trust-opentofu-workload-state-r1.json`. See
[workload key enrollment](../installation/trust-openbao.md#enroll-the-workload-state-key).

The Backup infrastructure root uses the separately wrapped 32-byte key
`homelab/v1/backup/opentofu/state/infrastructure/r1` with `golden-1`. Its
record is `secrets/wrapped/backup-opentofu-state-r1.json`.
[Backup infrastructure key enrollment](../installation/03-backup.md#prepare-the-infrastructure-state)
and independent YubiKey recovery passed.

Backup's workload root uses a separate 32-byte key under
`homelab/v1/backup/opentofu/state/workload/r1` with `golden-1`. Its record
is `secrets/wrapped/backup-opentofu-workload-state-r1.json`.
[Backup workload key enrollment](../installation/03-backup.md#prepare-the-backup-workload-root) and independent YubiKey recovery passed.

## OpenBao bootstrap records

| Material | Wrapped identifier | Record under `secrets/wrapped/` |
| --- | --- | --- |
| Shamir unseal share | `homelab/v1/trust/openbao-unseal/share-1/r1` | `trust-openbao-unseal-share-1-r1.json` |
| Initial root token for bootstrap administration | `homelab/v1/trust/openbao-bootstrap/initial-root-token/r1` | `trust-openbao-initial-root-token-r1.json` |

Both use `golden-1`. See the [OpenBao operator runbook](../installation/trust-openbao-initialize.md).

## OpenBao backup records

The [backup and restore jobs](../installation/trust-openbao-backup-operations.md)
use the restic password, R2 repository locator, and separate R2 writer and
reader records under `homelab/v1/trust/openbao-backup/`, wrapped with
`golden-1`. The locator has key ID
`homelab/v1/trust/openbao-backup/r2-repository/r1` and lives at
`secrets/wrapped/trust-openbao-r2-repository-r1.json` in the pinned private
submodule. Recovery can obtain the locator, restic password, and read-only
R2 credential independently of OpenBao.

## Transit recovery checks

For each required Talos Transit version, reserve
`homelab/v1/trust/openbao-transit-check/<name>/v<version>/r1` under
`golden-1` in the [manifest](../../secrets/manifest.json). The path is
`wrapped/trust-openbao-transit-check-<name>-v<version>-r1.json` relative to
`secrets/`. Backup's first reservation uses `talos-backup` and version `1`.
[Enrollment](../installation/trust-talos-kms.md#preserve-transit-recovery-checks)
wraps only the test ciphertext. The original key is recoverable through
OpenBao's Raft backups.

## Secrets protected through OpenBao

These inherit YubiKey protection through wrapped OpenBao unseal material. Their normal retrieval uses OpenBao.

| Material | Retrieval/use |
| --- | --- |
| Backup, Pi, and Metal Talos system-volume unlock material | Python KMS adapter using OpenBao transit. |
| Transit keys and required historical versions | Retained in OpenBao and recoverable snapshots. |
| Application/service credentials | OpenBao reads, including External Secrets Operator integration. |
| Published certificates and private keys | Trust cert-manager issues them. External Secrets Operator publishes selected TLS Secrets to OpenBao via `PushSecret`; each dependent cluster pulls its own via `ExternalSecret`. See the [certificate factory](../clusters.md#certificate-factory). |

The [central declarations](../../secrets/openbao/) mirror the `workload-kv`
and `transit` mounts. Backup's [Transit key](../../secrets/openbao/transit/talos-backup.yaml)
is `transit/talos-backup`. The [KMS setup](../installation/trust-talos-kms.md#configure-adapter-access)
binds its adapter to `auth/talos-kms/role/talos-backup`. YubiKey access
authorizes manual bootstrap. The running adapter uses its projected
service account identity. See [workload access](../installation/trust-workload-secrets.md)
for the separate operator and ESO policies.

Trust cert-manager ACME account keys and issued certificates live in
Kubernetes Secrets. The independent
[wrapped Cloudflare DNS token](../installation/trust-cert-manager.md) uses
`homelab/v1/trust/cert-manager/dns-api/cloudflare/r1`.

## Bootstrap coverage still to resolve

Specify storage, delivery, and any direct lookup identifiers for:

- TLS issuance and recovery for the [Trust-hosted Talos KMS endpoints](security.md#talos-kms-adapter).
- OpenBao recovery administration access.
- OpenTofu state-encryption and backend credentials for scopes outside Trust.
- UPS service/shutdown credentials (local administrator passwords are covered above).
- YubiKey programming access codes are deferred to [future improvements](../future.md).

Trust bootstrap material must remain accessible without its own OpenBao instance.

## Record and maintenance requirements

**Catalogue rules approved; production entries and consumer integrations pending.**

- Keep one wrapped record per independently managed credential, including one per ZFS encryption root.
- Map exact identifiers to encrypted-record filenames through the public manifest at `secrets/manifest.json`, following the [storage policy](encrypted-record-storage.md). Manifest schema and tooling belong to [helper implementation](helper-implementation.md).
- Finalize identifiers when resource boundaries are known. Keep missing node/pool names, ZFS encryption roots, Talos volume mappings, and bootstrap bundle contents explicitly TBD.
- Keep every bootstrap/recovery credential accessible without the service it helps recover.

Concrete entries remain planned until configured and verified.

Each registered credential needs its exact identifier, consumer, encrypted-payload reference, public protocol parameters, root-key and wrapping-context generations, record revision, recovery dependency, and status: planned, configured, or verified.

Record identifiers and metadata only. Never record golden-key bytes, HMAC responses, derived keys, or plaintext credentials.

Retain required older generations and payloads until migration and restore tests pass. Public protocol metadata must also appear in every standalone [Emergency Recovery Guide](../emergency-recovery-guide.md).
