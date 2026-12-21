# Manage workload secrets on Trust and Backup

Trust hosts OpenBao and runs External Secrets Operator (ESO) for Zot and
[certificate publication](certificate-delivery.md). Backup installs its
own ESO with [infrastructure](opentofu.md#backup-infrastructure). It
authenticates to Trust with [Backup service account tokens](#backup-eso-reader-access)
and reads Garage and Headlamp secrets from `workload-kv`.

Run grant changes against **Trust**. The workstation's `make -C secrets`
commands cover the **whole inventory**. [Check delivery](#verify-secret-delivery)
on the cluster that runs the workload.

Keep bootstrap and recovery credentials independent of OpenBao. The
images needed to start OpenBao and ESO must be available independently
of Zot.

## Deploy and bootstrap

The [Trust workload apply](trust-workloads.md#plan-and-apply) installs ESO,
Zot and both certificate publishers. On first setup, after restoration
or when grants change, confirm production OpenBao is unsealed.
Run from the homelab root in a [Trust admin shell](trust.md#open-an-admin-shell).

```zsh
make -C secrets list VERBOSE=1 &&
  make -C clusters/trust openbao-eso-preview
```

### Reconcile reviewed grants

Review the [operator policies](#inventory-policies), Trust publisher roles
and [Backup readers](#backup-eso-reader-access). The preview covers only the
readers. Bootstrap uses the wrapped root credential to reconcile the KV
mount, policies and roles. It preserves existing KV entries.

```zsh
make -C clusters/trust openbao-secrets-bootstrap
```

Bootstrap reads the grants back. Expect
`PASS: Backup ESO issuer, roles and policies match the inventory.`
[Check the inventory](#check-and-seed) before creating any missing entries.

## Inventory policies

The [workload bootstrap](../clusters/trust/openbao/bootstrap.sh) replaces
the two operator policies under their existing names. The [policy generator](../scripts/homelab/openbao_inventory.py)
uses the validated [OpenBao declarations](../secrets/openbao/) across all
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

For the [Garage server secrets](../docs/installation/03-backup.md#provision-garage-server-secrets),
both operator policies allow metadata reads for `backup/garage/rpc-secret`
and `backup/garage/admin-token`. Only the seed policy grants `create` on
their data paths. Neither operator policy can read the generated values.

## Backup ESO reader access

Check the [issuer](../clusters/backup/openbao/jwt-issuer.json), RS256
keys and [three reader grants](../docs/installation/03-backup.md#review-backup-reader-access)
against the [consumer inventory](../clusters/backup/openbao/consumers.json).
Check the [declaration links](../secrets/README.md#openbao-consumer-inventory)
for each `read` path.

For a new installation expect the `backup-eso` JWT mount and one role and
policy per reader. Check each `system:serviceaccount:<namespace>:<reader>`
subject and `backup-eso-<role>` audience. Permit token self-lookup and reads
of only the listed data paths. Stop on unrelated changes or deletions.

[Bootstrap](#deploy-and-bootstrap) recomputes the plan and verifies the
result against Git. Verify [actual delivery](../docs/installation/03-backup.md#verify-backup-workloads)
separately on Backup.

### Rotation, recovery and removal

- For planned rotation, [enroll the overlapping public keys](../docs/installation/03-backup.md#enroll-backups-public-signing-keys)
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

To add an entry, [write a declaration](../secrets/README.md#write-an-openbao-declaration)
and link its consumers.
Review and apply the [inventory policies](#inventory-policies) on Trust
before the first live check and after changing the grants. For HTTP 403,
compare the live policies with the generated grants.

Start from the repository root on the [prepared workstation](../README.md#workstation-setup)
with the private records checkout. OpenBao must be reachable and
unsealed. Each command that contacts OpenBao needs a YubiKey touch to
authorize a five-minute token. No Kubernetes session is required.

```sh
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
`min_decryption_version`. For example, [Backup](../secrets/openbao/transit/talos-backup.yaml)
still requires version 1 even if OpenBao reports version 2 as the latest.
The check never decrypts data, so a `PRESENT` result cannot prove that
a restored key will unlock an existing disk.
Use the [dedicated KMS targets](talos-kms-adapter.md#configure-openbao-and-deploy)
for first enrollment, adapter access and [independent recovery checks](talos-kms-adapter.md#preserve-transit-recovery-checks).
After registering another cluster, apply the updated
[inventory policies](#inventory-policies) so
the check token can inspect its key.

**After a rebuild or data loss, [restore OpenBao](trust-openbao-restore.md)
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
means seed skipped certificates and Transit keys. Only `check` inspects
those entries. On a new installation they may remain `MISSING` until
their dedicated workflows run.

## Rotate workload credentials

The operator plans and authorizes rotation separately from seeding.
Changing the declared size, format or bcrypt cost leaves existing KV
versions intact. A format change can cause the publisher helper to reject
the stored password even while `check` reports `PRESENT`. Never delete KV
metadata to force regeneration.

For [Zot's password and verifier](trust-zot.md#enroll-the-publisher),
coordinate both KV paths and their consumers. These are planning steps.
[Live rotation](../.worklog/todo/1-planned/prepare-independent-recovery.md) remains untested.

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

For [Garage server credentials](../clusters/backup/helm/charts/garage/templates/server-secrets.yaml),
confirm ESO has synced the new value on Backup before restarting the
Garage pod to reload its environment. Trust cert-manager and ESO handle
[certificate renewal and delivery](certificate-delivery.md).

For a planned Transit rotation, follow the [KMS recovery requirements](talos-kms-adapter.md#preserve-transit-recovery-checks)
for every version needed by surviving disks. Wrapped records follow the
separate [rotation and rollback policy](../docs/security/rotation-and-rollback.md).

## Verify secret delivery

- On Trust, [test the Zot publisher](trust-zot.md#enroll-the-publisher)
  and [check both certificate publishers](certificate-delivery.md#check-publication-on-trust).
- On Backup, [verify Garage and Headlamp](../docs/installation/03-backup.md#verify-backup-workloads).
  For login or sync failures, [inspect stores, ExternalSecrets and events](backup.md#troubleshoot-workload-delivery).
