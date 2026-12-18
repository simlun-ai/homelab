# Centralize OpenBao secret management

## Goal and scope

Make the repository answer four questions for every managed OpenBao secret.
Where does it live, how is it provisioned, how is it recovered and which
files use it? Drive provisioning from those same declarations.

Preserve existing paths, values, Transit key versions and workload identities
while workloads continue running.

## Outcome and handoff

The central inventory was implemented in [PR #97](https://github.com/simlun-ai/homelab/pull/97),
stacked on [Backup PR #95](https://github.com/simlun-ai/homelab/pull/95).
The inventory covers 22 wrapped record reservations and four OpenBao
declarations. The private records pin includes Backup's v1 Transit test ciphertext.
Trust now runs the [generated operator policies](../../docs/installation/trust-workload-secrets.md#inventory-policies).
The central commands passed [production verification](#production-verification)
before removal of the Trust JSON inventory and its check and seed commands.

The [certificate publisher migration](#certificate-publisher-migration)
and [Transit inventory](#transit-inventory) passed live verification.
[Separate KMS enrollment and authentication](#transit-enrollment-and-adapter-access)
passed a read-only comparison with the live Backup adapter grants.
Both workload plans showed no changes. The [live checks](#live-workload-verification)
passed, including [Backup Transit v1 recovery](#isolated-restore-of-the-production-snapshot)
from a production R2 snapshot. The isolated instance is sealed again and
its daily restore schedule is enabled.

The [documentation review](#documentation-review) is complete. The Backup
and Garage worklog on [PR #95](https://github.com/simlun-ai/homelab/pull/95)
tracks client connectivity, separate RPC and administration secrets,
Garage deployment and scoped S3 access. At handoff, certificate delivery
was verified through Backup's TLS Secret. The Ingress, signed S3 requests
and certificate renewal through Traefik still await verification.

## Plan

### 1. Inventory and design

- [x] Review active worklogs and identify the Backup branch as the implementation base.
- [x] Compare public wrapped records with the filenames at the private submodule pin.
- [x] Trace the KV, certificate and Transit provisioning paths, their consumers and recovery dependencies.
- [x] Define the ownership boundary, directory layout and declaration fields below.
- [x] Specify [bidirectional references](#bidirectional-references) and how [Bake will validate them](#offline-validation-in-bake).
- [x] Choose the [shared OpenBao HTTP client](#shared-openbao-http-client) and define its scope and authentication flow.
- [x] Specify the [operator experience](#operator-experience) and [idempotency guarantees](#idempotency-guarantees).
- [x] Link the stacked draft PR here after the first approved push.

### 2. Build the offline inventory

- [x] Add both missing Talos bootstrap references to the public wrapped manifest and test agreement with the existing helpers.
- [x] Add one YAML declaration for each of the four existing OpenBao entries. Preserve the current writers during the comparison.
- [x] Implement a shared strict loader and `make -C secrets validate`. Check paths, fields, method parameters, recovery combinations, derivation dependencies and cycles.
- [x] Add declaration references at existing uses of all four secrets. Update the strict JSON consumer loader and its tests while preserving the effective read grants.
- [x] Validate both directions of `usedBy` and check cluster read grants against the declared paths. Reject duplicate identities and conflicting declarations across the two stores.
- [x] Implement `make -C secrets list` for both stores, including provisioning and recovery. Add `VERBOSE=1` for descriptions and consumer files.
- [x] Test malformed declarations, duplicate fields, missing consumer files and invalid dependencies. Check that diagnostics identify the affected files without dumping values.
- [x] Test broken links in either direction, conflicting ownership and mismatched grants.
- [x] Test both list views.
- [x] Add the `secrets-validate` Bake target to `ci` and `default`, its offline stage in `ci/Dockerfile` and the public inputs in `.dockerignore`. Document it in `ci/README.md`.
- [x] Verify the direct command, isolated Bake target and full `make ci` run. Prove the filtered build detects a consumer omitted from `usedBy` and excludes `secrets/wrapped/`.

### 3. Migrate generated and derived secrets

- [x] Extract the Trust inventory's HTTPS request code into `scripts/homelab/openbao.py`. Test JSON responses, timeouts, permission failures and concurrent creation with mocked HTTP responses.
- [x] Share inventory logic across clusters and retain Trust's short-lived operator authorization. Scope the check and seed policies to the paths and operations each command needs.
- [x] Implement `make -C secrets check` for live metadata and `make -C secrets seed` for eligible missing entries. Preserve Zot field names, password format, bcrypt settings and recovery safeguards.
- [x] Automate the [idempotency checks](#idempotency-guarantees) with disposable inputs. Assert zero generation, hashing and secret writes on a second seed. Compare stored values and version numbers across runs.
- [x] Test interrupted and concurrent seeds, partial loss, deleted or destroyed versions, missing metadata and failed reads. Check exit codes, suggested actions and that output never includes test secrets or tokens.
- [x] Migrate callers and runbooks, then remove the superseded Trust inventory and old check and seed entry points. Keep the scoped Zot publisher and UI token workflows.

### 4. Migrate certificate publication

- [x] Generate the existing certificate factory inputs, publisher policies and smoke expectations from certificate declarations. Preserve the issuer, DNS names, release and namespace, Secret names and KV path.
- [x] Compare rendered resources and bootstrap output. Remove the superseded publisher JSON and update references.
- [x] Check the Trust workload plan, publisher grants and smoke tests. Investigate any proposed change before applying.

### 5. Migrate Transit provisioning

- [x] Inspect live Backup Transit metadata with the scoped check token.
- [x] Declare required versions, validate each KMS registration and check version availability through the shared HTTP client. Compare workload inputs and operator policies.
- [x] Confirm the updated inventory check against live OpenBao with the scoped check token.
- [x] Separate explicit first enrollment from authentication setup. Resolve the name and type from the registered declaration. Never recreate, replace or rotate a key during reconciliation.
- [x] Implement recovery checks against saved test ciphertext for the required versions. Exercise the in-pod command with disposable original, replacement and restored keys.
- [x] Enroll Backup's v1 test ciphertext on the original instance, verify repeat enrollment and commit the private record. Pin the private commit in the parent repository.

### 6. Verify the migration

- [x] Review the operator policy changes, apply them on Trust and compare both live policies and all four metadata checks with the inventory. Verify the Backup ESO reader configuration.
- [x] Compare live Zot versions before and after seeding the populated inventory. Expect zero creations and unchanged versions.
- [x] Compare certificate publisher and Transit role grants after their migrations.
- [x] Inspect both workload plans for unintended changes.
- [x] Verify Zot publisher authentication, Garage certificate delivery, Backup KMS listener health and snapshot coverage for required Transit versions.
- [x] Reseal the isolated instance and confirm its restore schedule is enabled.
- [x] Run Trust and Backup smoke tests. Record results and the limits of each check.

### 7. Document and hand off

- [x] Review the active architecture, security and recovery guides, inventory authoring instructions and operator workflows against the plan.
- [x] Clarify rehearsal cleanup and recovery dependencies, declaration authoring and explicit rotation responsibilities in the active guides.
- [x] Hand off separate RPC and administration declarations and client checks to the Backup and Garage task on [PR #95](https://github.com/simlun-ai/homelab/pull/95).
- [x] Finalize the handoff and move this log to `.worklog/done/` in the final commit before merge.

## Shared OpenBao HTTP client

Use OpenBao's HTTP API over verified HTTPS as the default for new Python
automation. The [shared client](../../scripts/homelab/openbao.py) uses
Python's standard library (`http.client` and `json`) to talk directly to
`https://bao.k8s-aux.simlun.se/v1/`. The operator can run inventory commands
without installing the `bao` CLI or opening a Kubernetes admin session.

The client verifies TLS, sets a ten-second socket timeout and limits JSON
responses to 64 KiB. It preserves HTTP error codes without reading error
bodies or retrying requests. The [shared inventory helper](../../scripts/homelab/openbao_inventory.py)
handles KV and Transit metadata, password generation, verifier derivation
and create-only writes. The [central commands](../../scripts/openbao_secrets.py)
and [Trust credential commands](../../scripts/trust_openbao_credentials.py) share
[Trust's YubiKey authorization](../../scripts/trust_openbao.py).

For each live inventory command, use the existing Trust authorization flow.

1. Touch the YubiKey to recover the wrapped OpenBao bootstrap credential.
2. Use that credential only to [mint a five-minute batch token](https://openbao.org/docs/api/auth/token/) with the command's policy and no default policy.
3. Use the scoped token for the operation. Keep both credentials in process memory and discard them on exit.

| Workflow | Access and responsibility |
| --- | --- |
| `list` and `validate` | Read public files offline. |
| `check` | Read KV metadata and [Transit key information](https://openbao.org/docs/api/secret/transit/#read-key) for declared paths. |
| `seed` | Read KV metadata, read only the source values required for derivation and create missing entries with [KV v2 check-and-set](https://openbao.org/docs/api/secret/kv/kv-v2/) (`cas=0`). |
| Certificate publication and workload delivery | Keep cert-manager and ESO responsible for reconciliation. |
| KMS enrollment and adapter access | Use the shared HTTPS client with the wrapped bootstrap credential. Only confirmed first enrollment creates a key. |
| KMS recovery checks | Enroll test ciphertexts with a five-minute token scoped to the adapter policy. During recovery decrypt them inside the OpenBao pod while Services are held. |
| Other bootstrap and disaster recovery | Retain the dedicated workflows. Review existing CLI helpers individually as those workflows change. |

## Operator experience

Run the commands from the repository root on the operator workstation.
`make -C secrets tools` installs the shared environment and `htpasswd`.
`list` and `validate` run offline. The [live commands](../../docs/installation/trust-workload-secrets.md#check-and-seed)
require the private records checkout and Trust's operator policies.
They show paths, actions and next steps without printing values, hashes
or tokens. The examples below omit the YubiKey prompt.

| Command | What the operator learns or changes | YubiKey |
| --- | --- | --- |
| `make -C secrets list` | Browse wrapped records and OpenBao declarations side by side | No |
| `make -C secrets list VERBOSE=1` | See descriptions and the repository files in `usedBy` where declared | No |
| `make -C secrets validate` | Check schemas, dependencies, ownership, reader grants and consumer links in both directions offline. | No |
| `make -C secrets check` | Compare declared OpenBao entries with live metadata, read-only | Yes |
| `make -C secrets seed` | Create reviewed, missing generated or derived KV entries | Yes |

### Review a declaration offline

Start with `list` to find the authoritative store and recovery method.
Use `VERBOSE=1` to trace a consumer before editing its declaration.
Wrapped records appear in manifest order. OpenBao entries follow in
dependency order. Only OpenBao declarations have descriptions and
`usedBy` lists. These examples show excerpts.

```text
$ make -C secrets list
STORE    ID OR PATH                                                    PROVISION    RECOVERY
wrapped  homelab/v1/trust/kms/trust-cp1/r1                             wrap         unwrap (golden-1)
openbao  transit/talos-backup                                          transit      snapshot
openbao  workload-kv/backup/garage/tls                                 certificate  reissue
openbao  workload-kv/trust/zot/publisher-password                      generate     snapshot
openbao  workload-kv/trust/zot/publisher-verifier                      derive       rederive

$ make -C secrets list VERBOSE=1
openbao  workload-kv/backup/garage/tls                                 certificate  reissue
  Garage S3 endpoint TLS certificate
  usedBy
    clusters/backup/openbao/consumers.json
    clusters/backup/helm/charts/garage/templates/tls.yaml
    scripts/trust_certificates.py

$ make -C secrets validate
PASS  22 wrapped records, 4 OpenBao declarations
```

Both `list` and `validate` report validation errors and exit nonzero.
`list` checks the whole inventory before printing any rows.

### Check, review, seed and verify

With Trust's OpenBao unsealed, authorize each live command with a YubiKey
touch for a short-lived, scoped OpenBao token. Run `check` first. It reads
metadata only and exits nonzero when an entry needs attention. For example,
an interrupted first setup might leave the password in place without its
verifier.

```text
$ make -C secrets check
PRESENT    workload-kv/trust/zot/publisher-password
MISSING    workload-kv/trust/zot/publisher-verifier  Review first creation from the existing password
PRESENT    transit/talos-backup
PRESENT    workload-kv/backup/garage/tls
```

Confirm that each proposed creation is new. If an entry previously existed
or its history is unclear, stop and investigate recovery. For a confirmed
first creation, run `seed` and then `check` again.

```text
$ make -C secrets seed
UNCHANGED  workload-kv/trust/zot/publisher-password
CREATED    workload-kv/trust/zot/publisher-verifier
EXTERNAL   transit/talos-backup
EXTERNAL   workload-kv/backup/garage/tls

1 created, 1 unchanged, 2 externally managed
```

Expect the follow-up check to report all four entries as `PRESENT`.
`EXTERNAL` identifies entries handled by other workflows. Only `check`
reports their live metadata status. Verify delivery and authentication
separately. On failure, report the affected path and next action, exit
nonzero and use `check` to see what succeeded before retrying.

## Idempotency guarantees

`seed` handles only OpenBao KV entries declared with `generate` or `derive`.
It uses randomness only for a first creation attempt. Running it again
against a populated inventory must preserve every value and version.
For the example above, a repeat run must produce this result.

```text
$ make -C secrets seed
UNCHANGED  workload-kv/trust/zot/publisher-password
UNCHANGED  workload-kv/trust/zot/publisher-verifier
EXTERNAL   transit/talos-backup
EXTERNAL   workload-kv/backup/garage/tls

0 created, 2 unchanged, 2 externally managed
```

| Condition | Required behavior |
| --- | --- |
| Current KV version is present | Skip generation, derivation and writes. Preserve even a salted bcrypt verifier byte for byte. |
| Reviewed first creation | Read metadata before generating. Create with KV v2 `cas=0`. Derive a missing verifier from the stored password, including after an interrupted run. |
| Another seed wins the race | Discard the local candidate and recheck metadata. Proceed only if the stored version is present. Use the winning password for any subsequent derivation. |
| Current version deleted or destroyed, or Zot verifier survives without its password | Report `RECOVER` and exit nonzero. Never generate a replacement. |
| Metadata cannot be read or validated | Report the error and stop. A failed read cannot authorize creation. |
| Certificate or Transit entry | Leave publication, provisioning and recovery to the dedicated workflows. Never infer that a missing Transit key is new. |
| Declaration changes or disappears | Never rotate, replace or delete an existing secret implicitly. Rotation and destructive recovery require separate operator decisions. |

Missing metadata can mean a new path or a complete
[KV metadata deletion](https://openbao.org/docs/secrets/kv/kv-v2/).
After data loss, restore and reconcile before seeding. A successful
create-only write cannot establish that the path has never existed.

## Repository audit

The audit used public configuration, helper code and pinned filenames.
It did not read private record contents or enumerate live OpenBao values.

| Source | Public wrapped entries | Pinned JSON filenames |
| --- | ---: | ---: |
| `main` at `8e74e00` | 16 | 18 |
| Backup PR #95 at `73292c2` | 19 | 21 |

Both audited revisions omitted `trust-talos-bootstrap.json` and
`backup-talos-bootstrap.json` from their manifests. Phase 2 added both to
the [public manifest](../../secrets/manifest.json) using the existing
`homelab/v1/<cluster>/talos/bootstrap/r1` identifiers and `golden-1`.
The original 19 entries and private submodule pin are unchanged.

### Offline verification

Both GitHub Actions runs for the plan at `7a19113` passed. For the first
Phase 2 checkpoint, local `CI_MOCK_SWAP=1 make ci` passed, including the
new test comparing every registered Talos client with the manifest.
Separate offline checks parsed all four declarations and confirmed each
`usedBy` file exists. With disposable inputs and mocked calls, the Zot
seed matched the password length, encoding, bcrypt settings and ESO field.
Garage matched the issuer, DNS names, publisher path, grant and delivery
template. The Backup KMS registration, simulated Transit bootstrap and
restore checks agreed on the key name and type.

Both GitHub Actions runs for `90389ad` passed. At the validator checkpoint,
`make -C secrets validate` passed for 21 wrapped records and four OpenBao
declarations. Local `CI_MOCK_SWAP=1 make ci` passed, including 12 inventory
tests. The network-disabled `helpers` stage ran the Make target with only
the allowlisted inputs and confirmed that `secrets/wrapped/` was absent.

Both GitHub Actions runs for `760c36b` passed. The reference checks passed
`make -C secrets validate` and `docker buildx bake secrets-validate`. A
disposable checkout included a mock private record. The filtered build
excluded it and passed, then failed as expected when an unlisted Helm
template referenced Garage TLS. The error named the template and the
declaration missing its `usedBy` entry.

The first full run caught a missing Trust workload lockfile in the Docker
allowlist. With the public lockfiles included, `CI_MOCK_SWAP=1 make ci`
passed all eleven targets, including 298 parent tests. The 54 focused
tests also passed outside Docker.

An offline comparison with `760c36b` found byte-for-byte identical
OpenTofu workload inputs for Trust (40 files) and Backup (13 files).
The Trust bootstrap script sent to the pod and the generated Backup
reader policy were also identical. No live credentials were used.

Both GitHub Actions runs for `22e282f` passed. The compact and verbose
lists showed all 21 wrapped records and four OpenBao declarations offline.
With a broken reference in a disposable checkout, both views failed before
printing any rows. All 23 inventory tests passed. Local
`CI_MOCK_SWAP=1 make ci` passed all eleven targets, including 301 parent tests.

Both GitHub Actions runs for `1883cf6` passed. At the shared client
checkpoint, all 16 focused tests and `make -C secrets validate` passed.
Mocked responses verified the TLS settings, timeout, response limit,
JSON handling and HTTP errors. A denied metadata read stopped the seed
before any write. After HTTP 400 or 403 on a create-only write, the seed
accepted the result only when a second read confirmed a present entry.
No live requests were made. Local `CI_MOCK_SWAP=1 make ci` passed all
eleven targets, including 309 parent tests.

Both GitHub Actions runs for `8684005` passed. The policy checkpoint
passed 58 focused tests and `make -C secrets validate`. These checks cover
exact grants across clusters, invalid paths, malformed KV versions, the
five-minute batch tokens and the bootstrap script's publisher arguments.
With a mock `bao` command, all bootstrap operations and policies outside
check and seed matched `8684005` byte for byte. Local
`CI_MOCK_SWAP=1 make ci` passed all eleven targets, including 314 parent tests.

An isolated BuildKit run used the pinned OpenBao 2.7.3 image, an in-memory
development server, disposable values and no external network. With the
rendered policies, check could read metadata for the three declared KV
entries and inspect the Backup Transit key. Seed could create both Zot
entries and read only the password value. Attempts to list, overwrite,
delete or access unrelated paths failed. OpenBao rejected an empty policy
body. A comment-only seed policy removed the old permissions when there
were no eligible entries. This rehearsal did not contact Trust.

Both GitHub Actions runs for `1ca0344` passed. At the central commands
checkpoint, 71 focused tests and `make -C secrets validate` passed.
The tests confirmed a repeat seed did no generation, hashing or writes.
Unreadable or contradictory metadata stopped the run before generation.
Local `CI_MOCK_SWAP=1 make ci` passed all eleven targets, including 327
parent tests and 91 component tests.

An ad hoc rehearsal used OpenBao 2.7.3 in memory with external networking
disabled. Both Make targets stopped without operator credentials. With
disposable bootstrap credentials in place of the YubiKey flow, the commands
used verified HTTPS and real scoped tokens. After an interruption between
Zot writes, seed reused the stored password and created only the verifier.
`htpasswd` verified the pair. Both central and Trust seed reruns preserved
the values and version 1. Two simultaneous creation attempts on a separate
test path produced one version. A soft-deleted password blocked seeding.

### Production verification

Both GitHub Actions runs for `098b81a` passed. On 2026-12-18 the operator
validated the public inventory and compared the two production ACLs with
the previous bootstrap at `73292c2`. Both matched. The Backup ESO preview
reported zero operations. The Trust workload bootstrap applied the new
policies and confirmed the Backup issuer, roles and policies.

A one-off read of the two ACLs confirmed that `trust-workload-check` and
`trust-workload-seed` matched the generated policies. With YubiKey
authorization, `make -C secrets check` reported all four entries as
`PRESENT`. The first seed and a repeat both reported
`0 created, 2 unchanged, 2 externally managed`. A separate scoped metadata
read before and after the repeat confirmed version 1 and identical
creation times for both Zot entries. The comparison read no secret values.

### Trust inventory cleanup

The central YAML declarations now supply both seed inputs and the Zot
publisher password format. The existing Trust Make targets still stream
the publisher password and UI token to a pipe. Only `make -C secrets tools`
installs `htpasswd`. The bootstrap policy and publisher arguments matched
`098b81a` byte for byte after the cleanup.

All 92 focused tests passed. Local `CI_MOCK_SWAP=1 make ci` passed all
eleven targets, including 330 parent tests and 91 component tests.
With disposable OpenBao 2.7.3 and simulated YubiKey recovery, both
credential commands rejected non-pipe output before authorization. The
scoped publisher retrieved the seeded password. The UI token had only
the root policy and a non-renewable one-hour lifetime. The cleanup
made no production changes. The [live publisher check](#live-workload-verification)
followed the migration.

### Certificate publisher migration

Both GitHub Actions runs for the Trust inventory cleanup at `05b5d74`
passed. The [Trust publisher helper](../../scripts/trust_certificates.py)
now selects all `certificate` entries from the validated inventory.
The path determines the release, namespace, role and mount-relative key.
Trust bootstrap uses one inventory read for the operator policies and
publisher grants. The chart still uses `letsencrypt-production`.
Validation rejects other issuers, invalid paths, conflicting or overlong
release names and missing publisher links.

On 2026-12-18, an offline comparison against `05b5d74` staged both workload
roots, rendered the Garage certificate factory with Helm 4.3.3 and ran
the bootstrap script with a stand-in for `bao`. Both roots' public inputs,
all six rendered resources, the bootstrap arguments and the policy and
role commands matched byte for byte. The chart digest was unchanged.
Local `CI_MOCK_SWAP=1 make ci` passed all eleven targets, including 335
parent tests and 91 component tests. No production changes were made.

Both GitHub Actions runs for `29c340d` passed. The operator's Trust
workload plan showed no changes. The live `trust-eso-cert-backup-garage`
policy and `auth/trust-eso/role/cert-backup-garage` binding matched the
generated grants. All 25 Trust smoke checks passed, including publication.

### Transit inventory

On 2026-12-18 the operator used a five-minute `trust-workload-check` token
to read `transit/keys/talos-backup`. The name and `aes256-gcm96` type
matched. OpenBao reported only version 1, latest version 1 and minimum
decryption version 1. Minimum available version, minimum encryption
version and automatic rotation period were all zero. The key was not
soft-deleted. The later [isolated restore](#isolated-restore-of-the-production-snapshot)
tested decryption with the restored key.

The [Backup declaration](../../secrets/openbao/transit/talos-backup.yaml)
requires version 1. Each registration in [Trust's registry](../../clusters/trust/tofu-workload/talos-kms.json)
must point to `secrets/openbao/transit/talos-<cluster>.yaml`, including
clusters with no nodes yet. Offline tests cover swapped links between
clusters, missing registrations and invalid version lists.

The read-only inventory check reports `RECOVER` if a required version is
absent, newer than the reported latest version, trimmed or below the
minimum decryption version. A higher minimum encryption version alone
does not block recovery. Malformed version limits give `ERROR`. Seeding
still skips Transit. The staged Trust and Backup workload input digests
and generated operator policies matched the pre-change baseline.
Provisioning, restore procedures and production state are unchanged.

An ad hoc check with a disposable client accepted the operator's reported
version set and limits. It also checked 18,000 combinations of required
and listed versions, latest version and availability and decryption
limits using versions 1 through 4. Every request was a simulated metadata
GET. Local `CI_MOCK_SWAP=1 make ci` passed all eleven targets, including
342 parent tests and 91 component tests.

Both GitHub Actions runs for `c9e8acd` passed. On 2026-12-18 the operator
validated all 21 wrapped records and four OpenBao declarations. The live
check reported all four entries as `PRESENT`, including Backup's required
Transit version 1. This verified metadata only.

### Transit enrollment and adapter access

The [Trust helper](../../scripts/trust_openbao_kms.py) replaces the combined
shell bootstrap. Both targets use the validated registry and declaration
before recovering the existing bootstrap credential. They contact OpenBao
over HTTPS without a Kubernetes admin session.

- `openbao-kms-create` requires a confirmed first enrollment for a missing
  key. It enables the mount if needed, rechecks absence and verifies the
  result. A healthy existing key is left alone. A missing key with
  historical version requirements needs recovery.
- `openbao-kms-auth` checks the Transit mount, key and required versions
  before any writes. It reconciles the Kubernetes auth method, policy and
  role. It skips matching settings and reads back changes.

On 2026-12-18, a network-isolated rehearsal used the pinned OpenBao
2.7.3 binary, two disposable in-memory servers with local TLS and a test
service account CA. Against the previous bootstrap at `c9e8acd`, both
new operations issued only GETs. Fresh enrollment with simulated
confirmation and access setup on the second server produced the same
Kubernetes host, policy text and complete role. Repeating both operations
issued only GETs. After rotation, access setup accepted a retained version
1. Raising the minimum decryption version to 2 blocked both operations
without writes.

Local `CI_MOCK_SWAP=1 make ci` passed all eleven targets, including 352
parent tests and 91 component tests. Both workload input digests and
the generated inventory policies were unchanged.

Both GitHub Actions runs for `8736468` passed. On 2026-12-18 the operator
ran the authentication helper with an ad hoc client restricted to six
GETs. The Transit mount, key metadata and Kubernetes auth mount passed.
The auth config, `talos-backup` ACL and role each reported `UNCHANGED`.
This compared managed fields without writing or attempting a login.

### Transit recovery checks

The previous production check encrypted and decrypted a fresh message
after restore. A replacement key could pass. The [enrollment target](../../docs/installation/trust-talos-kms.md#preserve-transit-recovery-checks)
encrypts a fixed public message on the original instance for each
registered key and required version. It verifies the adapter's update-only
policy before minting the scoped token. New records need confirmation,
exclusive wrapping and independent recovery. Existing records must decrypt
before new versions can be enrolled. Missing files found in local private
Git history require recovery.

The public [manifest](../../secrets/manifest.json) reserves a separate
wrapped test ciphertext for Backup v1. The key stays in OpenBao. The
[production restore](../../runbooks/trust-openbao-restore.md#import-and-unseal)
unwraps the records before initializing Raft. After unseal, verification
checks the bootstrap token and Zot secret, then decrypts each saved
ciphertext in the pod. No record can be generated during restore.

On 2026-12-18, ad hoc tests used the pinned OpenBao 2.7.3 binary inside
a network-isolated build with local TLS, tmpfs, simulated YubiKey
responses and the shared wrapping implementation. The actual verification
shell and CLI ran locally in place of Kubernetes exec.

- A second key with the same name and version passed a fresh round trip
  and failed the new check. Repeat enrollment rejected it.
- The original v1 record remained unchanged and decryptable after rotation
  and raising the encryption minimum to v2. Both versions verified together.
- A fresh single-node Raft server failed the v1 check with its own key.
  After importing the first server's snapshot and unsealing with the
  original share, the bootstrap token, Zot and saved v1 checks passed.

Local `CI_MOCK_SWAP=1 make ci` passed all eleven targets with 359 parent
tests and 91 component tests. Trust and Backup workload input digests and
the generated inventory policies were unchanged. Routine smoke tests
stay read-only and need no additional wrapped credentials.

Both GitHub Actions runs for `74cccf3` passed. On 2026-12-18 the operator
validated 22 wrapped record reservations and four OpenBao declarations.
On the original production instance, `openbao-kms-recovery-enroll` for
Backup reported `CREATED` after wrapping and independently recovering the
v1 test ciphertext. A second run decrypted the saved ciphertext and
reported `UNCHANGED`.

The `secrets/wrapped` pin advances from `27077dc` to `a4c4de7` on private
`main`. Its only change adds `trust-openbao-transit-check-talos-backup-v1-r1.json`.
The original key remains in OpenBao.

### Live workload verification

On 2026-12-18 at `6264665`, the operator ran the Backup workload plan.
OpenTofu refreshed the Garage namespace, OpenBao readers and Garage
release and proposed no changes. The [Trust plan](#certificate-publisher-migration)
had also shown no changes at `29c340d`.

- **Trust passed 25/25 smoke checks.** These included production OpenBao
  health, certificate publication, Zot verifier sync, TLS with HTTP/2 on
  the Backup KMS listener and both scheduled Jobs.
- **Backup passed 16/16 smoke checks.** ESO, reader token grants, SecretStores
  and Garage TLS sync passed. The [earlier fingerprint comparison](https://github.com/simlun-ai/homelab/blob/27401a04e68defdc337336580ad28225b8e8fa9c/.worklog/doing/set-up-backup-and-garage.md#backup-workload-root)
  matched Trust's leaf certificate to Backup's `garage/garage-tls` Secret.
  Serving and renewing the certificate through Traefik await the Garage Ingress.
- **Zot accepted the existing publisher credential.** The operator sent
  an empty upload request with `digest=invalid` under `homelab/zot-verification`.
  Anonymous access returned HTTP 401. With the password retrieved through
  the scoped OpenBao helper, Zot reached digest validation and returned
  HTTP 400. This checked authorization without publishing an image.

### Isolated restore of the production snapshot

The December 17 scheduled restore Job had succeeded, but its pod was gone
and its logs were unavailable. On 2026-12-18 the operator ran
`make -C clusters/trust openbao-restore-plan` to verify the latest
completed R2 backup independently. The manual restore matched that receipt.

| Evidence | Value |
| --- | --- |
| Restic snapshot ID | `29363a0193bbc56b4dd29d3d0b0df0bc4d81e539d5c0256311c461e14e5eb276` |
| Raft SHA-256 | `5def335f9c57ab26c84972e8e6e706ee7e09d254e9367192a6097d2620994694` |
| Snapshot creation | 2026-12-18 02:00:08 UTC (`1797559208`) |
| OpenBao, restic and kubectl versions | `2.7.3`, `0.18.1` and `v1.37.1` |
| Restore Job | `openbao-restore-transit-check-20261218` |
| Snapshot age at import verification | 1,564 seconds |

1. The operator suspended only the `openbao-restore` CronJob and confirmed
   both schedules were idle. Production backups stayed enabled.
2. A one-off Job from that CronJob replaced the disposable rehearsal claim.
   The operator captured `RESTORE PASSED` immediately after completion.
   The ID, digest and creation time matched. The import reported `sealed=true`.
3. `make -C clusters/trust openbao-restore-unseal` unsealed
   `openbao-restore/openbao-restore-0` with the original wrapped share.
4. An ad hoc check recovered the independently wrapped v1 test ciphertext
   and bootstrap token with the YubiKey. Inside the isolated pod, the CLI
   used loopback TLS and the rehearsal CA. Decryption at
   `transit/decrypt/talos-backup` returned the expected fixed message.
   The [production verification target](../../runbooks/trust-openbao-restore.md#import-and-unseal)
   addresses `openbao/openbao-0` and was excluded from this rehearsal.
5. The operator sealed the isolated instance, confirmed it was initialized
   and sealed, then resumed the restore CronJob and verified it was enabled.

This snapshot recovered the original `talos-backup` v1 key required by
the [declaration](../../secrets/openbao/transit/talos-backup.yaml). The
rehearsal ran on an existing Trust cluster. It did not rebuild production,
boot Backup against the isolated instance or test future key versions.
The receipt reports snapshot age. Total recovery time was not recorded.

### Documentation review

Both GitHub Actions runs for `71335d0` passed. The review resolved three
gaps in the active guides.

- The [emergency guide](../../docs/emergency-recovery-guide.md#inspect-the-scheduled-rehearsal)
  and [operator runbook](../../docs/installation/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
  now distinguish the recurring rehearsal from a production rebuild.
  Capture receipts while the pods exist, reseal before resuming the
  schedule and keep the release for the next import.
- The [security guide](../../docs/security/security.md#trust-bootstrap-kms)
  now separates offline R2 verification from the [isolated restore](../../docs/backup-and-restore.md#openbao-disaster-recovery-rehearsal)
  on running Trust. Recovery after coordinator loss remains unverified.
- The [authoring guide](../../docs/layout.md#write-an-openbao-declaration)
  links each method to a real declaration. The [rotation guidance](../../docs/installation/trust-workload-secrets.md#rotate-workload-credentials)
  explains why changing YAML or repeating `seed` preserves existing values.
  Coordinated Zot password and verifier rotation remains untested.

The receipt filters passed with simulated Job logs. The documented
reseal command ran against a disposable OpenBao 2.7.3 server over TLS
with Kubernetes and token recovery simulated. It resumed the simulated
schedule after a verified seal, including when already sealed. An active
or unsuspended schedule, rejected token or missing seal confirmation
prevented the patch. No additional live operations were performed.
All four provisioning and recovery pairs matched the public declarations.
Local `CI_MOCK_SWAP=1 make ci` passed all eleven targets with 359 parent
tests and 91 component tests. Both GitHub Actions runs for `27401a0` passed.

### Existing provisioning and recovery

| Logical OpenBao path | Current producer | Consumer and recovery |
| --- | --- | --- |
| `workload-kv/trust/zot/publisher-password` | `make -C secrets seed` generates 32 random bytes as unpadded base64url in `value` | Operator publishing to Zot and verifier derivation. Restore from a snapshot. |
| `workload-kv/trust/zot/publisher-verifier` | The same seed derives `htpasswd` for user `publisher` with bcrypt cost 12 | Trust ESO supplies Zot. Rederive from the original password when recovery permits. |
| `workload-kv/backup/garage/tls` | Trust cert-manager and ESO PushSecret publish `tls.crt` and `tls.key` from `cert-backup-garage/endpoint-tls` | Backup ESO syncs `garage/garage-tls`. Republish or reissue. Garage Ingress is pending. |
| `transit/talos-backup` | [Explicit first enrollment](../../docs/installation/trust-talos-kms.md#first-enrollment-only) creates an `aes256-gcm96` key | The Trust-hosted Talos KMS adapter uses Transit for Backup. Restore all required key versions from a Raft snapshot. |

Trust's bootstrap replaced the former `trust/*` grants with exact paths
under the existing operator policy names. The separate Zot publisher
and ESO permissions are unchanged. The Backup ESO preview covers only
Backup reader access.

The [Garage declaration](../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
supplies `cert-backup-garage` to Trust bootstrap, OpenTofu and smoke
checks. Backup's [reader inventory](../../clusters/backup/openbao/consumers.json)
separately grants access to the mount-relative `backup/garage/tls` path.

Keep the adapter image, hostname, service address and nodes in
`clusters/trust/tofu-workload/talos-kms.json`. The registry points to
the key declaration. The adapter and restore checks must continue to
agree on `talos-backup`.

## Declaration contract

Each managed secret has one authoritative store. Directly wrapped bootstrap
and recovery records remain independent of OpenBao. Workload entries and
Transit keys use OpenBao and its Raft backups. Kubernetes delivery copies,
certificate issuance and encrypted backups do not create a second wrapped
inventory entry. Preserve the [coordinator-local storage rules](../../docs/security/encrypted-record-storage.md).

Use one public file per logical OpenBao entry. Strip `secrets/openbao/`
and `.yaml` to obtain the logical path. The first directory is the literal
mount name. KV v2 API segments such as `data` and `metadata` belong in
the client. The Transit API uses `transit/keys/<name>` for key management.

```text
secrets/openbao/
├── workload-kv/
│   ├── trust/zot/
│   │   ├── publisher-password.yaml
│   │   └── publisher-verifier.yaml
│   └── backup/garage/
│       └── tls.yaml
└── transit/
    └── talos-backup.yaml
```

Require a nonempty `description`, `provision.method` and its parameters,
`recovery.method` and a nonempty `usedBy` list of repository-relative files.
These references help trace consumers. They grant no permissions. Keep
reader grants with the consuming cluster and delivery in workload charts.
Check declared paths and identities offline. A metadata audit cannot
detect two different names holding identical secret bytes.

| Provision method | Inputs | Recovery method |
| --- | --- | --- |
| `generate` | `format` (`base64url` or `hex`), `bytes` | `snapshot` |
| `derive` | `algorithm` (`htpasswd-bcrypt`), mount-relative `source` naming a generated password, `username`, `cost` | `rederive` |
| `certificate` | `issuer` (`letsencrypt-production`), `dnsNames` | `reissue` |
| `transit` | `type` (`aes256-gcm96` for the current Talos KMS adapter) | `snapshot` with `recovery.requiredVersions`, a nonempty list of distinct positive integers |

Use plain YAML without explicit tags or duplicate keys. The loader
accepts [htpasswd costs from 4 to 17](https://httpd.apache.org/docs/2.4/programs/htpasswd.html)
and preserves Zot's cost of 12. Generated passwords used for derivation
must fit [bcrypt's 72-byte input limit](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#bcrypt)
after encoding.

The [Garage TLS declaration](../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
points to the Trust certificate publisher, Backup reader and delivery
template.

```yaml
description: Garage S3 endpoint TLS certificate
provision:
  method: certificate
  issuer: letsencrypt-production
  dnsNames:
    - s3.k8s-aux.simlun.se
recovery:
  method: reissue
usedBy:
  - clusters/backup/openbao/consumers.json
  - clusters/backup/helm/charts/garage/templates/tls.yaml
  - scripts/trust_certificates.py
```

Defer `operator-input` until a consumer needs it. Reject undeclared fields
and duplicate YAML keys. Keep secret values out of the declarations,
OpenTofu inputs and state, command lines, logs and workstation files.

## Bidirectional references

List each consumer file once in the declaration's `usedBy`. At each use,
point back to the declaration with its full repository-relative path.
In YAML, Helm templates, Python, shell and Terraform, place the comment
immediately above the reference, as in
[`garage/templates/tls.yaml`](../../clusters/backup/helm/charts/garage/templates/tls.yaml).

```yaml
dataFrom:
  - extract:
      # OpenBao declaration: secrets/openbao/workload-kv/backup/garage/tls.yaml
      key: backup/garage/tls
```

In JSON, use a `declaredIn` field beside the relevant reference. For
[`consumers.json`](../../clusters/backup/openbao/consumers.json), pair
each read path with its own declaration so a reader can have several grants.

```json
{
  "namespace": "garage",
  "name": "garage-tls",
  "read": [
    {
      "path": "backup/garage/tls",
      "declaredIn": "secrets/openbao/workload-kv/backup/garage/tls.yaml"
    }
  ]
}
```

The explicit read path still determines access. Check that it matches
the declaration under `workload-kv/` and belongs to the consuming cluster.
Neither `declaredIn` nor `usedBy` grants access.

## Offline validation in Bake

Use `make -C secrets validate` as the single entry point for declaration,
ownership, dependency, grant and reference checks. Compare the links
from both directions independently.

1. Follow every `usedBy` path. Require an existing consumer file that
   points back to the same declaration.
2. Scan the supported public consumer files for declaration comments
   and `declaredIn` fields, including files absent from all `usedBy` lists.
   Require each referenced YAML declaration to exist and list the consumer.
3. Exit nonzero on any mismatch. Report both paths and which reference
   needs correcting.

The `secrets-validate` target belongs to both `ci` and `default`. It
inherits `_common` and disables caching for the network-disabled check
stage. The Docker allowlist includes the public source paths independently
of `usedBy`. The [scan](../../scripts/homelab/secret_references.py) excludes
private records, historical archives and generated files. It checks explicit
links at file level. It cannot infer unmarked uses in arbitrary code.

Run `docker buildx bake secrets-validate` for isolated feedback. Both local
development and GitHub Actions already use `make ci` for the full suite.
