# Deploy the Trust-hosted Talos KMS for Backup

Backup is the first deployment of the [shared adapter](../security/security.md#talos-kms-adapter).
Use the same image and chart for Pi and Metal when those clusters are ready.
Trust's own bootstrap KMS continues to run on `ups-aux`.

## Prepare the image and Backup registration

From the homelab checkout root on the operator workstation, follow
[Publish the first image](trust-zot.md#publish-the-first-image) to build
and push the ARM64 adapter to Trust's Zot registry and record its digest.

In [the KMS registry](../../clusters/trust/tofu-workload/talos-kms.json), set `image` to
`registry.k8s-aux.simlun.se/homelab/talos-kms@sha256:...` using that digest. In
`clusters.backup.nodes`, add the first Backup node's actual Talos hardware
UUID as the key and its static early-boot IP as the value. Point
`clusters.backup.declaredIn` to the [Transit declaration](../../secrets/openbao/transit/talos-backup.yaml).
An empty node map leaves that cluster undeployed.

The [registry validator](../layout.md#public-secret-inventory) checks the
link for every cluster, including those with no nodes yet. For Backup,
`recovery.requiredVersions: [1]` records the version needed by existing
disks. Reserve a [wrapped test record](../security/yubikey.md#transit-recovery-checks)
in the public manifest for each required version. Verify the links and
reservations with `make -C secrets validate` before committing the public settings.

Create a UniFi internal DNS record for `kms-backup.k8s-aux.simlun.se`
pointing to `10.10.0.202`. The chart requests that IP from Trust MetalLB
and issues a public TLS certificate with the existing production
cert-manager issuer. The Service preserves the client IP. The adapter
checks the configured source-IP and UUID pair before each RPC. The
allowlist limits which traffic the service accepts within the trusted
network.

## Configure OpenBao and deploy

Run these commands from the repository root on the operator workstation
with the [shared tools](../layout.md#public-secret-inventory) installed,
`secrets/wrapped` initialized and Trust OpenBao reachable and unsealed.
The KMS targets validate the public inventory and require a registered
`KMS_CLUSTER`. Each uses one YubiKey touch to recover the
[bootstrap credential](../security/openbao-unseal.md#manual-root-token-use)
in memory and contacts OpenBao directly over HTTPS. None requires a
Kubernetes admin session.

**Backup already has its Transit key.** Skip to [configure adapter access](#configure-adapter-access).
If a previously used key or required version is missing, stop and
[restore OpenBao](../../runbooks/trust-openbao-restore.md). Creating a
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
errors with the [inventory check](trust-workload-secrets.md#check-and-seed)
before retrying. Verify [snapshot coverage](../backup-and-restore.md#trust-restore-outline)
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

Update the [private checkout](../security/encrypted-record-storage.md#checkout-and-updates)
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
[snapshot coverage](../backup-and-restore.md#trust-restore-outline) separately.

### Deploy the adapter

```sh
make -C clusters/trust tofu-workload-plan
```

For the first registration, expect one new Helm release,
`helm_release.talos_kms["backup"]`, and no other changes. Apply and wait for
the certificate and the adapter.

```sh
make -C clusters/trust tofu-workload-apply
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n talos-kms wait --for=condition=Ready certificate/talos-backup --timeout=5m'
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n talos-kms rollout status deployment/talos-backup --timeout=5m'
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n talos-kms get service/talos-backup'
```

Expect the Service at `10.10.0.202`. The rollout confirms the TLS listener
is ready. The first Backup boot verifies OpenBao login and actual unlock.
Each RPC exchanges the current projected pod identity for a short-lived
OpenBao batch token, then calls the cluster's scoped Transit endpoint.

## Verify the first encrypted Backup boot

Use `https://kms-backup.k8s-aux.simlun.se:443` for both Talos KMS volume
keys. Follow [Backup's first encrypted boot](03-backup.md#first-encrypted-boot)
to verify and record that `STATE` and `EPHEMERAL` unlock.

If unlock fails, check the Backup console and the `talos-backup` pod logs.
Verify the [boot assets](03-backup.md#prepare-the-boot-assets) supply the
registered address before `STATE` opens. Check time sync, DNS resolution to
`10.10.0.202`, the [registered UUID and source IP](#prepare-the-image-and-backup-registration),
and [adapter readiness](#deploy-the-adapter). Confirm OpenBao is unsealed.

After verifying a clean workload plan, follow the [encrypted workload state
publication procedure](trust-openbao.md#publish-encrypted-workload-state).
