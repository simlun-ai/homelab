# Operate the Talos KMS adapter

Trust hosts the [adapter](../docs/security/security.md#talos-kms-adapter)
and OpenBao Transit. Backup uses them to unlock Talos `STATE` and
`EPHEMERAL`. Run the OpenBao commands against **Trust**. The argument
`KMS_CLUSTER=backup` selects the **client** whose Transit key and access
you are managing.

- For an existing cluster, [check the adapter on Trust](#deploy-the-adapter)
  and [verify Backup unlock after recovery](backup-recovery.md#verify-backup-kms-after-trust-recovery).
  Preserve the original Transit key and versions.
- [Pi](../.worklog/todo/1-planned/prepare-pi-bootstrap.md) and [Metal](../.worklog/todo/3-deferred/prepare-metal-bootstrap.md) are planned clients. Reuse the image and chart once each
  cluster has its own registration.
- Trust boots through a [separate KMS on `ups-aux`](main-coordinator.md).

## Prepare the image and Backup registration

The [KMS registry](../clusters/trust/tofu-workload/talos-kms.json)
already pins the ARM64 adapter in [Zot](trust-zot.md) by digest. Reuse
the pinned image. During a rebuild, recover the retained Zot claim and
[verify the pull](trust-openbao-restore.md#restore-service-and-scheduled-jobs).
For an empty registry or an image change, [publish from the workstation](trust-zot.md#publish-the-first-image)
and review the reported digest against `image` before applying a changed pin.

For a new client, map actual Talos hardware UUIDs to static early-boot
IPs under `nodes`. An empty map skips deployment. Check that the
[trusted network path](../docs/network.md#trust-kms-endpoint-readiness)
preserves each node's source IP through to the adapter.
Point `declaredIn` to its
[Transit declaration](../secrets/openbao/transit/talos-backup.yaml).
Backup requires version 1 for existing disks. Reserve a
[wrapped test record](../secrets/yubikey.md#transit-recovery-checks) per
required version and run `make -C secrets validate` before committing.

The [Trust workload apply](trust-workloads.md#plan-and-apply) deploys the
adapter at `kms-backup.k8s-aux.simlun.se` (`10.10.0.202`). The Service
preserves the client IP. The adapter checks each source IP and UUID pair
before requesting Transit operations.

## Configure OpenBao and deploy

Run these commands from the repository root on the operator workstation
with the [shared tools](../secrets/README.md) installed,
`secrets/wrapped` initialized and Trust OpenBao reachable and unsealed.
The KMS targets validate the public inventory and client registration.
Each uses one YubiKey touch to recover the
[bootstrap credential](../docs/security/openbao-unseal.md#manual-root-token-use)
in memory and contacts OpenBao directly over HTTPS. None requires a
Kubernetes admin session.

**Backup already has its Transit key.** Skip to [configure adapter access](#configure-adapter-access).
If a previously used key or required version is missing, stop and
[restore OpenBao](trust-openbao-restore.md). Creating a
key with the same name cannot recover existing disks.

### First enrollment only

Use the following example only when setting up a cluster that has never
used a Transit key. Substitute the newly registered cluster name.

```sh
make -C clusters/trust openbao-kms-create KMS_CLUSTER=backup
```

Check the full path at the terminal prompt. For a first Backup enrollment
the confirmation would be `create transit/talos-backup`. Only confirm
after establishing that the key is new. The helper enables Transit if
needed, checks the key is still absent, [creates it](https://openbao.org/docs/api/secret/transit/#create-key) and verifies its
metadata. First enrollment requires `requiredVersions: [1]`. An existing
healthy key gives `UNCHANGED` without a prompt or write. Investigate
errors with the [inventory check](workload-secrets.md#check-and-seed)
before retrying. Verify [snapshot coverage](../docs/backup-and-restore.md#trust-restore-outline)
for the new key before relying on it for recovery.

### Configure adapter access

The authentication target checks the Transit mount, key type and required
versions before writing anything. It never writes to Transit. It configures
the Kubernetes auth method, the cluster's encrypt/decrypt policy and
[its role](https://openbao.org/docs/api/auth/kubernetes/#createupdate-role).
It verifies changes by reading them back.

```sh
make -C clusters/trust openbao-kms-auth KMS_CLUSTER=backup
```

On an already configured Backup installation, expect `UNCHANGED` for
`auth/talos-kms/config`, `sys/policies/acl/talos-backup` and
`auth/talos-kms/role/talos-backup`. A new or corrected setting reports
`CONFIGURED`. Review any unexpected changes before deploying.

### Preserve Transit recovery checks

Run this step on the healthy original instance after adapter access is
configured. Backup's v1 test ciphertext is enrolled and pinned in
`secrets/wrapped`. For Backup v1, expect `UNCHANGED` without a creation
prompt. **Never enroll during recovery.** If a previously enrolled record
is missing, recover it from the private repository.

Update the [private checkout](../docs/security/encrypted-record-storage.md#checkout-and-updates)
to its current `main` first. Review any local changes before continuing.

```sh
git -C secrets/wrapped status --short --branch
```

```sh
make -C clusters/trust openbao-kms-recovery-enroll KMS_CLUSTER=backup
```

The helper checks the key and adapter policy, then obtains a five-minute
batch token with the adapter's update-only grants. These allow
[encryption with an existing key](https://openbao.org/docs/api/secret/transit/#encrypt-data)
without granting key creation. It unwraps and decrypts existing records
first. Expect `UNCHANGED` for each one. An unreadable record, a decryption
failure or a missing file found in local Git history stops enrollment.

For a new record, confirm the key and version at the terminal, for example
`enroll talos-backup v1`. The helper encrypts a fixed public message for
that version and verifies decryption. Touch the YubiKey to wrap the test
ciphertext, then touch again to verify independent recovery. Expect
`CREATED` and the relative path. The Transit key stays in OpenBao.
Repeat the command to verify the saved record. Review and publish the
private record before updating the parent submodule pin.

After rotation, add the new version to `recovery.requiredVersions`, reserve
its record and repeat enrollment while that version can still encrypt.
Keep the versions and test records required by surviving disks. Verify
[snapshot coverage](../docs/backup-and-restore.md#trust-restore-outline) separately.

### Deploy the adapter

Once the [workload release](trust-workloads.md#plan-and-apply), pinned image
and adapter grants are in place, check from a
[Trust admin shell](trust.md#open-an-admin-shell).

```zsh
kubectl -n talos-kms wait --for=condition=Ready certificate/talos-backup --timeout=5m &&
  kubectl -n talos-kms rollout status deployment/talos-backup --timeout=5m &&
  kubectl -n talos-kms get service/talos-backup
```

Expect `10.10.0.202`. Readiness checks the listener. Each RPC exchanges
the projected pod identity for a short-lived batch token, then calls
the scoped Transit endpoint. Verify actual unlock on Backup.

## Verify the first encrypted Backup boot

Use `https://kms-backup.k8s-aux.simlun.se:443` for both Talos KMS volume
keys. Follow [Backup's first encrypted boot](../docs/installation/03-backup.md#first-encrypted-boot)
to verify and record that `STATE` and `EPHEMERAL` unlock.

If unlock fails, check the Backup console and the `talos-backup` pod logs
on Trust.
Verify the [boot assets](../docs/installation/03-backup.md#prepare-the-boot-assets) supply the
registered address before `STATE` opens. Check time sync, DNS resolution to
`10.10.0.202`, the [registered UUID and source IP](#prepare-the-image-and-backup-registration),
and [adapter readiness](#deploy-the-adapter). Confirm OpenBao is unsealed.
