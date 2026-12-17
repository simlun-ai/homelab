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
make -C clusters/trust openbao-eso-preview
make -C clusters/trust openbao-secrets-bootstrap
```

Expect the `external-secrets` namespace and Helm release in the plan.
Bootstrap uses the existing wrapped OpenBao root credential to create or
reconcile the mount, policies, and ESO roles. It leaves existing KV
entries intact. The inventory commands use that credential to mint a
five-minute token scoped to metadata reads and, for seeding, creation.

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

```sh
make -C clusters/trust openbao-secrets-check
make -C clusters/trust openbao-secrets-seed
make -C clusters/trust openbao-secrets-check
```

The first check will report missing entries on a fresh mount. Seed
creates missing `generate` entries with KV v2 check-and-set. Reruns keep
existing entries. The inventory is in
[`clusters/trust/openbao/inventory.json`](../../clusters/trust/openbao/inventory.json).
Include a path, [declaration link](../layout.md#link-consumers-to-declarations),
owner, consumers, strategy and recovery instruction for each entry.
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
