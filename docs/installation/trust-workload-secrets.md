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
It cannot read the verifier, update existing values or access Garage TLS
or Transit. The separate Zot publisher, ESO reader and certificate publisher
policies retain their own grants. Changes to the generated policies take
effect when bootstrap runs. Offline validation does not check live grants.

## Backup ESO reader access

Use the reviewed [public issuer record](../../clusters/backup/openbao/jwt-issuer.json)
and [consumer inventory](../../clusters/backup/openbao/consumers.json).
Pair each `read` path with its [declaration](../layout.md#openbao-consumer-inventory),
list the inventory in `usedBy` and run `make -C secrets validate` before preview.
From the operator workstation at the repository root, run
`make -C clusters/trust openbao-eso-preview`. Touch the YubiKey for Trust
and the OpenBao bootstrap credential. Preview reads the live auth and ACL
configuration. It makes no writes and covers only the Backup reader changes.

The first rollout should enable the dedicated `backup-eso` JWT mount,
configure the Backup issuer and RS256 keys, write the
`backup-eso-garage-tls` policy and bind the `garage-tls` role. Review the
subject, audience and exact data path. Investigate unexpected changes or
deletions before continuing.

After review, run `make -C clusters/trust openbao-secrets-bootstrap`.
This recomputes the plan, runs the existing KV and Trust workload bootstrap,
then applies the reader changes and compares the live settings with Git.
A repeat preview should report zero changes. Readback verifies configuration.
Verify login and effective permissions separately when Backup ESO is deployed.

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

The [central commands](../../scripts/openbao_secrets.py) use the public YAML
inventory across clusters. They have been tested on disposable OpenBao.
Review and apply the [inventory policies](#inventory-policies) on Trust
before the first live check. An HTTP 403 can mean the existing policies
still cover only Trust.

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
| `RECOVER` | Stop and investigate. A deleted or destroyed version, a surviving verifier without its password or a mismatched Transit key needs recovery review. |
| `ERROR` | Check connectivity, permissions and the reported entry. Repeat the check. |

**After data loss, restore OpenBao before seeding.** Removing all KV
metadata makes a previously used path look new. If any missing password
or verifier may have existed, establish its history first.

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

A repeat run leaves existing values and versions unchanged. For the
current inventory expect `0 created, 2 unchanged, 2 externally managed`.
`EXTERNAL` means seed skipped the certificate and Transit key. Only
`check` inspects those entries. Expect four `PRESENT` results.

### Existing Trust commands

```sh
make -C clusters/trust openbao-secrets-check
make -C clusters/trust openbao-secrets-seed
make -C clusters/trust openbao-secrets-check
```

These Trust commands still process only the entries in
[`clusters/trust/openbao/inventory.json`](../../clusters/trust/openbao/inventory.json)
during migration. Each command uses a YubiKey touch to mint its scoped token
without the default policy. The first check reports missing entries on a
fresh mount. Seed uses [KV v2 check-and-set](https://openbao.org/docs/api/secret/kv/kv-v2/#createupdate-secret)
with `cas=0` to create missing entries. Reruns keep existing entries.
`operator-input` and `restore` entries report required
action when missing. Deleted or destroyed KV versions report `recover`.
The commands report statuses and exit nonzero when any entry needs action.

After a rebuild, restore OpenBao from its Raft backup before running the
check. Use the recovery instructions for missing entries. Transit keys
are outside this KV inventory and must retain the key versions used by
existing Talos disks.

## Verify secret delivery

Verify a live consumer with the [Zot publisher checks](trust-zot.md#enroll-the-publisher).
See the [experiment archive](../experiments/trust/eso-smoke.md) for the
original allow, deny and refresh results.
