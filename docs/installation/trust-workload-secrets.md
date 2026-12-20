# Trust workload secrets

The Trust workload root defines External Secrets Operator (ESO). It uses
OpenBao's KV v2 mount `workload-kv` to supply Kubernetes Secrets to
workloads that start after OpenBao is unsealed. Bootstrap and OpenBao
recovery credentials remain independently recoverable. The images needed
to start OpenBao and ESO must be available independently of Zot.

## Deploy and bootstrap

With Trust running and OpenBao unsealed, run from the homelab checkout:

```sh
make -C clusters/trust tofu-workload-plan
make -C clusters/trust tofu-workload-apply
make -C secrets validate
make -C clusters/trust openbao-eso-preview
make -C clusters/trust openbao-secrets-bootstrap
```

Expect the `external-secrets` namespace and Helm release in the plan.
Bootstrap uses the existing wrapped OpenBao root credential to create or
reconcile the mount, policies, and ESO roles. It leaves existing KV
entries intact.

## Inventory policies

The [workload bootstrap](../../clusters/trust/openbao/bootstrap.sh) replaces
the two operator policies under their existing names. The [policy generator](../../scripts/homelab/openbao_inventory.py)
uses the validated [OpenBao declarations](../../secrets/openbao/) across all
clusters. Review declaration paths, provisioning methods and derivation
sources before running bootstrap. The ESO preview covers Backup reader
changes only.

| Five-minute batch token policy | Exact permissions |
| --- | --- |
| `trust-workload-check` | Read [KV metadata](https://openbao.org/docs/api/secret/kv/kv-v2/#read-secret-metadata) and [Transit key information](https://openbao.org/docs/api/secret/transit/#read-key) for each declared entry. |
| `trust-workload-seed` | Read metadata and create values for `generate` and `derive` entries. Read values only where a derivation names the entry as its source. |

For Zot, seed can read the publisher password to derive the bcrypt verifier.
It cannot read the verifier, update existing values or access TLS entries
or Transit. The separate Zot publisher, ESO reader and certificate publisher
policies retain their own grants. Changes to the generated policies take
effect when bootstrap runs. Offline validation does not check live grants.

For the [Garage server secrets](03-backup.md#provision-garage-server-secrets),
both operator policies allow metadata reads for `backup/garage/rpc-secret`
and `backup/garage/admin-token`. Only the seed policy grants `create` on
their data paths. Neither operator policy can read the generated values.

## Backup ESO reader access

Use the reviewed [public issuer record](../../clusters/backup/openbao/jwt-issuer.json)
and [consumer inventory](../../clusters/backup/openbao/consumers.json).
Pair each `read` path with its [declaration](../layout.md#openbao-consumer-inventory),
list the inventory in `usedBy` and run `make -C secrets validate` before preview.
From the operator workstation at the repository root, run
`make -C clusters/trust openbao-eso-preview`. Touch the YubiKey for Trust
and the OpenBao bootstrap credential. Preview reads the live auth and ACL
configuration. It makes no writes and covers only the Backup reader changes.

On a new installation expect the dedicated `backup-eso` JWT mount,
the Backup issuer and RS256 keys, and a policy and role for each reader.
The Garage server rollout added the `backup-eso-garage-server`
policy and the `garage-server` role. Verify the
subject `system:serviceaccount:garage:garage-server-reader` and audience
`backup-eso-garage-server`. The policy permits token self-lookup and
reads of exactly the two Garage server data paths. The `garage-tls`
role and policy should stay unchanged. Investigate unexpected changes
or deletions before continuing.

After review, run `make -C clusters/trust openbao-secrets-bootstrap`.
This recomputes the plan, runs the existing KV and Trust workload bootstrap,
then applies the reader changes and compares the live settings with Git.
A repeat preview should report zero changes. Readback verifies configuration.
Verify login and effective permissions separately when Backup ESO is deployed.

On 2026-12-18 Trust applied just those two Backup reader changes.
The issuer, roles and policies matched the inventory on readback.
The next preview reported zero operations. Backup later verified
[delivery through both readers](03-backup.md#configure-the-garage-reader-identity).

On 2026-12-19, the [Backup Headlamp rollout](03-backup.md#publisher-and-reader-verification)
added only the `backup-eso-headlamp-tls` policy and `headlamp-tls` JWT
role in the reader preview. Readback matched the inventory and the repeat
preview reported zero operations. Check the subject
`system:serviceaccount:headlamp:headlamp-tls-reader` and audience
`backup-eso-headlamp-tls`. Allow token self-lookup and read access to
`workload-kv/data/backup/headlamp/tls` only. Separately, bootstrap gives
`trust-workload-check` metadata access to this entry and configures the
Trust publisher. The seed policy stays unchanged.

### Rotation, recovery and removal

- For planned rotation, [enroll the overlapping public keys](03-backup.md#enroll-backups-public-signing-keys)
  and review the diff. Preview and bootstrap before relying on the new signer.
  After verifying the new signer and allowing old tokens to expire, repeat
  with the retired key removed.
- After rebuilding Backup, verify the issuer and public keys against the
  replacement cluster before re-enrolling. Remove obsolete keys promptly.
  After restoring Trust, preview and reconcile against current Git.
- To revoke a grant, remove the consumer from the inventory. Remove the
  inventory from the declaration's `usedBy` once the last grant for that
  path is gone. Keep an explicit empty `consumers` list when removing
  the final reader. Preview and bootstrap to delete the role and its
  marked policy. The mount and
  KV entry remain. Remove the local Secret and workload references separately.
  Rotate exposed credentials if needed.
- The bootstrap checks the mount description, policy ownership comment
  and role policy binding. It stops on a conflict. Review ownership before
  retrying. If a write fails, preview again to see what remains.

## Check and seed

The [central commands](../../scripts/openbao_secrets.py) use the
[public YAML inventory](../../secrets/openbao/) across clusters.
Follow the [declaration guide](../layout.md#write-an-openbao-declaration)
to add an entry and link its consumers.
Review and apply the [inventory policies](#inventory-policies) on Trust
before the first live check and after changing the grants. For HTTP 403,
compare the live policies with the generated grants.

Start from the repository root on the operator workstation with the
[public code submodule](../layout.md#public-secret-inventory) and private
`secrets/wrapped` checkout initialized. OpenBao must be reachable and
unsealed. Each command that contacts OpenBao needs a YubiKey touch to
authorize a five-minute token. No Kubernetes session is required.

```sh
make -C secrets tools
make -C secrets check
```

`check` reads KV metadata and Transit key information. It exits nonzero
if any entry needs attention. Review each reported path before proceeding.

| Result | Operator action |
| --- | --- |
| `PRESENT` | Leave the entry in place. Check delivery and authentication separately. |
| `MISSING` | Confirm a first creation. For certificates, inspect the Trust publisher. For Transit, investigate recovery before using the key. |
| `RECOVER` | Stop and investigate. Review deleted or destroyed entries, a surviving verifier without its password, a mismatched Transit key or an unavailable decryption version. |
| `ERROR` | Check connectivity, permissions and the reported entry. Repeat the check. |

For Transit, `check` verifies the key name, type, deletion status and
latest version. Each version listed in `recovery.requiredVersions` must
appear in the key metadata and meet both `min_available_version` and
`min_decryption_version`. For example, [Backup](../../secrets/openbao/transit/talos-backup.yaml)
still requires version 1 even if OpenBao reports version 2 as the latest.
The check never decrypts data, so a `PRESENT` result cannot prove that
a restored key will unlock an existing disk.
Use the [dedicated KMS targets](trust-talos-kms.md#configure-openbao-and-deploy)
for first enrollment, adapter access and [independent recovery checks](trust-talos-kms.md#preserve-transit-recovery-checks).
After registering another cluster, apply the updated
[inventory policies](#inventory-policies) so
the check token can inspect its key.

**After a rebuild or data loss, [restore OpenBao](../../runbooks/trust-openbao-restore.md)
from its Raft backup before checking or seeding.** Removing all KV metadata
makes a previously used path look new. If any missing entry may have
existed, establish its history first. Retain all Transit key
versions needed to unlock existing Talos disks.

Once every missing generated or derived entry is approved for creation,
run the following commands. The first command acts on all eligible paths.

```sh
make -C secrets seed
make -C secrets check
```

`seed` inspects every eligible path before writing. It stops on unreadable
metadata or evidence of partial loss. It creates missing entries with
[KV v2 check-and-set](https://openbao.org/docs/api/secret/kv/kv-v2/#createupdate-secret)
and `cas=0`. After an interruption or a concurrent creation, it derives
a missing verifier from the password stored in OpenBao. If a command fails,
run `check` to see which entries were created before retrying.

A repeat run leaves existing values and versions unchanged. `EXTERNAL`
means seed skipped the certificate and Transit key. Only `check` inspects
those entries. On a new installation they may remain `MISSING` until
their dedicated workflows run.

On 2026-12-18, before adding the Garage server declarations, both
production operator policies matched the generated grants. All four
entries reported `PRESENT`. A repeat seed reported
`0 created, 2 unchanged, 2 externally managed`. Both Zot entries remained
at version 1 with unchanged creation times.

Later that day, only the new Garage RPC secret and administration token
reported `MISSING`. Seeding created both, left both Zot entries unchanged
and skipped Transit and Garage TLS. All six entries then reported `PRESENT`.
A repeat seed reported `0 created, 4 unchanged, 2 externally managed`.

## Rotate workload credentials

The operator plans and authorizes rotation separately from seeding.
Changing the declared size, format or bcrypt cost leaves existing KV
versions intact. A format change can cause the publisher helper to reject
the stored password even while `check` reports `PRESENT`. Never delete KV
metadata to force regeneration.

For [Zot's password and verifier](trust-zot.md#enroll-the-publisher),
coordinate both KV paths and their consumers. These are planning steps.
Live rotation remains untested.

1. Use `make -C secrets list VERBOSE=1` to identify password users,
   derived verifiers and delivery configuration. Plan how to recover
   the matching pair if rollout fails.
2. Arrange an authorized update of both entries. Derive the new verifier
   from the exact replacement password. The seed policy cannot update
   either entry. Allow for a period when the two writes and ESO delivery
   are out of sync.
3. Check that ESO delivered the verifier and Zot accepts the new
   credential. Verify the old credential no longer works and anonymous
   publishing remains denied. Confirm a subsequent Raft backup covers
   the new pair. After restoring an older snapshot, review any credentials
   it may have reactivated before restoring client access.

Trust cert-manager handles renewal and ESO handles [publication](trust-cert-manager.md#publish-the-garage-certificate).
If a Backup endpoint serves a stale certificate, check delivery to
[Garage](03-backup.md#verify-garage-https) or [Headlamp](03-backup.md#troubleshoot-backup-headlamp-certificate-delivery).

For a planned Transit rotation, follow the [KMS recovery requirements](trust-talos-kms.md#preserve-transit-recovery-checks)
for every version needed by surviving disks. Wrapped records follow the
separate [rotation and rollback policy](../security/rotation-and-rollback.md).

## Verify secret delivery

Verify a live consumer with the [Zot publisher checks](trust-zot.md#enroll-the-publisher).
See the [experiment archive](../experiments/trust/eso-smoke.md) for the
original allow, deny and refresh results.
