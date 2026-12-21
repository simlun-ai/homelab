# 03 - Backup

`backup-cp1` runs Talos and Kubernetes on an encrypted OS mirror.
[Trust's KMS adapter](../../../../runbooks/trust-talos-kms.md) unlocks `STATE` and `EPHEMERAL`.
A separate [ZFS key](#install-the-backup-zfs-key) unlocks `backup-data`
for Garage. [Garage and Headlamp](#backup-workload-results) are deployed.

| Starting point | Procedure |
| --- | --- |
| Running cluster | [Open an admin shell](#open-an-admin-shell) and [run the smoke suite](#smoke-test-the-running-installation). |
| OS mirror intact after Trust recovery | [Check KMS unlock](#verify-backup-kms-after-trust-recovery) with the existing Kubernetes state. |
| Reinstalling the OS with an existing data mirror | [Prepare Talos](#review-and-validate-the-config), verify the original keys, then [reuse the mirror](#reuse-the-existing-backup-data-mirror). |
| First installation with blank data disks | [Install Talos](#review-and-validate-the-config), bootstrap Kubernetes and [commission new storage](#commission-new-backup-storage). |
| Unknown data disks | Keep them disconnected from Backup and [identify the pool](#identify-the-existing-zfs-pool) before booting with them. |

Run from the repository root on the Backup LAN. Use the [prepared workstation](../../../../README.md#workstation-setup)
with the private `secrets/wrapped` checkout and touch the YubiKey when prompted.

## Open an admin shell

Reuse the Backup shell while its countdown is active. To start one, run
from the repository root in a regular terminal.

```zsh
make -C clusters/backup admin-session
```

Touch the YubiKey once. At the `[backup,7h59m]` prompt, verify the node.

```zsh
kubectl get nodes
talosctl version
```

Expect `backup-cp1`. Use a separate terminal for Trust. Type `exit` to remove
the temporary credentials. Normal shell history settings apply.
See [interactive admin sessions](../../../../docs/security/security.md#interactive-admin-sessions)
for expiry and operations requiring a separate touch.

## Smoke test the running installation

The suite reuses an active Backup session or prompts for a YubiKey touch.

| When to run | Command | Coverage |
| --- | --- | --- |
| After the infrastructure root is ready | `make -C clusters/backup smoke-test-infrastructure` | 17 checks covering Talos, Kubernetes, encrypted storage, LocalPV, MetalLB, Traefik, ESO, cert-manager and Metrics Server. |
| After the workload root is ready | `make -C clusters/backup smoke-test-workload` | 17 checks covering OpenBao readers, secret delivery, Garage, Headlamp and viewer access to metrics. |
| Routine verification | `make -C clusters/backup smoke-test` | All 34 checks in one session with one summary. |

Each read-only check reports pass or fail. A failure returns a nonzero exit
status. Both Garage and Headlamp must be deployed for the workload suite.

## Inspect ZFS storage

```zsh
make -C clusters/backup zfs-status
```

The [read-only report](02-trust.md#inspect-zfs-storage) shows all imported
pools, member health, capacity, filesystems, volumes and snapshots.

## Verify Backup KMS after Trust recovery

With the original OS mirror intact, verify the [recovered Transit key and
adapter](02-trust.md#clean-reinstall-and-openbao-recovery) first. On the
next controlled cold boot, leave the USB installer out, watch the console
and check both system volumes.

```zsh
make -C clusters/backup install-status
```

Expect `STATE: ready (LUKS2)` and `EPHEMERAL: ready (LUKS2)`.
[Diagnose failed unlock](../../../../runbooks/trust-talos-kms.md#verify-the-first-encrypted-backup-boot)
before another boot. Keep the existing identity and etcd. On 2026-12-11
both volumes unlocked after Trust's production OpenBao restore.
For an intact installation, continue with the [smoke suite](#smoke-test-the-running-installation).

## Review and validate the config

Validate the [rendered bundle](../../../../clusters/backup/talos/rendered/backup-cp1.yaml)
with disposable credentials and the recorded installer.

```zsh
make -C clusters/backup validate
```

Expect strict metal validation to pass. Match the [disk identities](../../../../docs/inventory.md#disk-identities)
by stable link. Only the Intel SATA SSD and Intenso USB SSD belong to
`talos:boot` (RAID1). The two 8 TB Seagates hold the separate data mirror.
Device names can change across boots.

Before installing, confirm Trust is running, OpenBao is unsealed and the
[KMS adapter](../../../../runbooks/trust-talos-kms.md#deploy-the-adapter) is ready at
`kms-backup.k8s-aux.simlun.se` (`10.10.0.202:443`). Keep these available
through every Backup boot.

## Enroll and validate the Backup identity

**On a rebuild**, recover the original Talos identity and verify that
the wrapped ZFS key can be read before overwriting the OS.

```zsh
make -C clusters/backup install-config-validate zfs-key-verify
```

Use `backup-talos-bootstrap.json` and `backup-data-zfs-r1.json` in
`secrets/wrapped`. Stop if either is missing or fails verification.
The key check verifies recovery of 32 bytes. Pool unlock is checked
[after boot](#verify-the-backup-data-mirror-after-reboot). Preserve the
[Garage bindings](#garage-deployment-and-persistence-results) and both
encrypted OpenTofu states. With Backup shut down, disconnect the two data
enclosures for the OS install. Leave the Intenso OS disk connected.

**First installation only.** If the Talos identity has never been enrolled,
run `make -C clusters/backup secrets-init`. Push the wrapped record in the
private submodule and the updated parent pin. Run
`make -C clusters/backup install-config-validate` to recover the identity
and validate the full configuration in memory. Reuse an existing record.

## Prepare the boot assets

The [maintenance ISO](../../../../clusters/backup/talos/backup-cp1.schematic.yaml)
boots the installer environment. Talos pulls the digest-pinned v1.14.8
installer from [`talos/release.json`](../../../../clusters/backup/talos/release.json).
Its [schematic](../../../../clusters/backup/talos/backup-cp1-zfs.schematic.yaml)
includes `siderolabs/zfs` and the rendered config loads the kernel module.
Both images set `10.10.0.15` on `eno1` before unlock, use `10.10.0.1` for
gateway and DNS, and include the [Intenso USB quirk](../../../../docs/inventory.md#disk-identities).

Use `make -C clusters/backup iso` for download and checksum verification
alone. To write installation media, identify the spare whole USB disk
on the workstation by model, size and serial. Unmount its filesystems.

```zsh
lsblk -p -o NAME,SIZE,MODEL,SERIAL,TRAN,MOUNTPOINTS
```

**This erases the selected USB disk.** Enter its full device path after
checking it. The target verifies the ISO, overwrites the device using
`sudo` and compares the written bytes.

```zsh
(
  printf 'Whole installer USB disk to erase: '
  read -r device && [[ -n "$device" ]] &&
    make -C clusters/backup iso-write DEVICE="$device"
)
```

## First encrypted boot

Boot the USB in UEFI mode. Keep the console visible and wait for maintenance
mode at `10.10.0.15`. Run only when ready to write both OS disks.
The helper validates the configuration in memory and checks the enrolled
hardware UUID and both exact OS disk links before applying.

```zsh
make -C clusters/backup install-config-apply
```

If interrupted, check the console before retrying. Once installation
completes, remove the USB and cold-boot from the OS mirror. Check early
networking, DNS, time sync and KMS unlock.

```zsh
make -C clusters/backup install-status
```

Require `STATE: ready (LUKS2)` and `EPHEMERAL: ready (LUKS2)`.
For unlock failures, [check Trust, time and registration](../../../../runbooks/trust-talos-kms.md#verify-the-first-encrypted-backup-boot).
For a wait on `ext-zfs-service`, [check the kernel module](#recover-a-boot-waiting-on-the-zfs-service).

The first encrypted cold boot passed on 2026-11-28. The ZFS-enabled
image was verified by upgrade on 2026-12-12. A direct reinstall with
that image and restoration of the existing mirror remain untested.

## Bootstrap Kubernetes

Only for a fresh cluster with empty etcd, run
`make -C clusters/backup bootstrap` once. The helper verifies the hardware
UUID before requesting bootstrap. If interrupted, check health before
considering another attempt. Preserve any existing etcd or recovery state.

```zsh
make -C clusters/backup cluster-health
```

Allow up to five minutes for etcd and Kubernetes. Require a healthy,
schedulable `backup-cp1`. Bootstrap and readiness passed on 2026-12-11.

- With the original mirror, [restore its key and reuse it](#reuse-the-existing-backup-data-mirror).
- For a new pool, [commission blank disks](#commission-new-backup-storage).

## Reuse the existing Backup data mirror

Keep the original Seagates disconnected until the key is back on
encrypted `EPHEMERAL`. Preserve the original pool, both members and all
child datasets. **Never wipe, repartition, initialize or replace them
during an OS rebuild.**

### Install the Backup ZFS key

With Kubernetes ready, deliver the existing
`secrets/wrapped/backup-data-zfs-r1.json` key to `backup-cp1`.
Authorize key recovery separately even in a Backup admin shell.

```zsh
make -C clusters/backup zfs-key-install
```

The helper verifies the hardware UUID and the destination mount before
sending the key to a temporary pod over authenticated Kubernetes exec.
Expect `PASS: root-only ZFS key verified on encrypted EPHEMERAL.` and
namespace deletion. The file `/var/lib/backup-zfs/keys/data.key` must be
root-owned, mode `0600`. After interruption inspect the `backup-zfs-key-*`
namespace. Repeating the target verifies the existing file against the
wrapped key. Stop on a mismatch.

### Reconnect the original mirror

Shut Backup down cleanly, reconnect both original enclosures and cold-boot
with Trust available. The [ZFS extension](https://github.com/siderolabs/extensions)
attempts pool import during startup. Check import and key availability
separately before deploying storage consumers.

## Inventory the data disks

```zsh
make -C clusters/backup storage-inventory
```

Check the running ZFS extension, partitions and signatures. Match both
[Seagate enclosure links](../../../../docs/inventory.md#disk-identities) and capacities
(8,001,563,221,504 bytes each). Stop if either member is absent or ambiguous.

## Verify the Backup data mirror after reboot

```zsh
make -C clusters/backup install-status cluster-health zfs-status
```

Require both encrypted system volumes ready and Kubernetes healthy.
Check the report for `backup-data` and both members `ONLINE` without errors,
and `keystatus=available` on the encryption root. If the pool or key is
missing, stop and capture the console, inventory and report before any
manual import or unlock. Preserve the disks and original key.

A controlled reboot on 2026-12-13 verified automatic import and key
availability on the installed node. If the rebuild lost Kubernetes state,
restore [infrastructure](#deploy-backup-infrastructure) first, then
[recover the Garage bindings](#recover-garage-bindings) before applying workloads.

## Deploy Backup infrastructure

The [Backup infrastructure root](../../../../clusters/backup/tofu/) installs all
six components together. Run from the repository root on the operator
workstation in a [Backup admin shell](#open-an-admin-shell).

Confirm `backup-cp1` is Ready and schedulable and the [encrypted mirror](#verify-the-backup-data-mirror-after-reboot)
is online with its key available. If the control-plane `NoSchedule` taint
remains, [reconcile the Talos configuration](#reconcile-the-running-talos-configuration)
first.

### Prepare the infrastructure state

Use the [private state checkout](../../runbooks/trust-opentofu-bootstrap.md#1-prepare-tools-and-the-state-checkout)
`../homelab-opentofu-state` on `main` with a single writer. Resolve pending
recovery or unpublished state before pulling. Keep plaintext in RAM.

Backup already has a [wrapped state key](../../../../secrets/yubikey.md#opentofu-state-keys).
On rebuild, recover the latest encrypted `backup-infrastructure.tfstate`
and its matching key.
If either is missing, stop. To check the key or resume interrupted enrollment
after the record was written, run `make -C clusters/backup tofu-key-verify`.

**First enrollment only.** For a new root with no previous key or state,
run `make -C clusters/backup tofu-key-enroll`. Touch the YubiKey for wrapping
and again for independent recovery. Commit and push the record in the private
submodule, then commit and push the updated parent pin before using the key.

### Plan and apply Backup infrastructure

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-plan
```

Plan and apply each require a YubiKey touch for the state key, even in an
admin shell. On an empty cluster with new state, expect **13 additions**
across five namespaces, seven Helm releases and one StorageClass.

<a name="install-and-verify-backup-zfs-localpv"></a>

| Component | Expected configuration |
| --- | --- |
| [ZFS LocalPV](../../../../clusters/backup/tofu/zfs-localpv.tf) | `zfs-localpv` in `openebs-zfs`. The `backup-zfs-retain` class uses `backup-data`, `Retain`, `WaitForFirstConsumer` and [allows expansion](https://github.com/hashicorp/terraform-provider-kubernetes/blob/v3.5.0/kubernetes/resource_kubernetes_storage_class_v1.go#L67-L72). |
| [MetalLB](../../../../clusters/backup/tofu/metallb.tf) | `metallb` in `metallb-system`, then `backup-metallb-config`. The control-plane speaker advertises assigned addresses from `backup-services` on VLAN 10 using Layer 2. Pool `10.10.0.210–10.10.0.219`, automatic allocation off. |
| [Traefik](../../../../clusters/backup/tofu/traefik.tf) | After the pool, `traefik` in its own namespace requests `10.10.0.210` on TCP 443 only. Its IngressClass is non-default. The controller reads Secrets across all namespaces. |
| [External Secrets Operator](../../../../clusters/backup/tofu/external-secrets.tf) (ESO) | Controller, webhook and certificate controller in `external-secrets` share a pinned image digest. [Values](../../../../clusters/backup/helm/values/infrastructure/external-secrets.yaml) enable namespaced `SecretStore` and `ExternalSecret`, disable PushSecrets and cluster-wide variants, and set `rbac.serviceAccountTokenCreate: false`. |
| [cert-manager](../../../../clusters/backup/tofu/cert-manager.tf) | Local issuance in `cert-manager`. [Values](../../../../clusters/backup/helm/values/infrastructure/cert-manager.yaml) retain standard CRDs including Order and Challenge, with ACME controllers disabled. Only Trust has ACME issuers and the Cloudflare token. |
| [Metrics Server](../../../../clusters/backup/tofu/metrics-server.tf) | After cert-manager, the release in `kube-system` uses a self-signed Issuer and Certificate. CA injection enables APIService TLS verification. [`--kubelet-insecure-tls`](../../../../clusters/backup/helm/values/infrastructure/metrics-server.yaml) applies only to the kubelet connection. |

Stop on unexpected changes, replacements, deletions or any request for
Cloudflare credentials. For an empty plan, skip apply and publication,
and run the [verification checks](#verify-and-publish-backup-infrastructure).
Otherwise review the fresh plan at the apply prompt before confirming.

```zsh
make -C clusters/backup tofu-apply
```

### Verify and publish Backup infrastructure

Wait for certificate issuance and API registration. Expect CPU and memory
values for `backup-cp1`, 17/17 checks and a successful LAN connection.

```zsh
kubectl -n kube-system wait --for=condition=Ready --timeout=120s \
  issuer.cert-manager.io/metrics-server-issuer certificate.cert-manager.io/metrics-server &&
  kubectl wait --for=condition=Available --timeout=120s apiservice/v1beta1.metrics.k8s.io &&
  kubectl top nodes &&
  make -C clusters/backup smoke-test-infrastructure &&
  nc -vz -w 5 10.10.0.210 443
```

If apply or verification fails, [inspect the failure](#recover-from-a-failed-infrastructure-deployment)
before retrying. After successful verification, **only if state changed**,
run `make -C clusters/backup tofu-plan` again and require zero changes.
Then publish the encrypted infrastructure state to the private repository's
`main` branch. The [publisher](../../../../scripts/tofu_publish.py) checks the
envelope, key ID and, for existing state, lineage and increasing serial.

```zsh
make -C clusters/backup tofu-state-publish
```

Review [Garage storage](#garage-storage-design) and [prepare both workloads](#prepare-the-backup-workload-root).
Each workload owns its Service, Ingress, TLS Secret and namespaced ESO
reader grants. Use `spec.ingressClassName: traefik` and the local TLS Secret.

<a name="backup-metrics-server-results"></a>

**Verified 2026-12-20.** All 17 infrastructure checks passed, including
local certificate issuance and APIService TLS verification. The plan was
empty. The operator also verified node metrics in
[Headlamp](#verify-the-backup-headlamp-certificate-and-login). The original
rollout was incremental. A fresh combined install and a live PVC resize
remain untested.

### Recover from a failed infrastructure deployment

Inspect the local encrypted state before retrying. If OpenTofu reports
`errored.tfstate`, keep the workstation running. Recover **before another
plan, apply or pull** using the exact RAM path printed by the helper.

```zsh
make -C clusters/backup tofu-state-recover \
  TOFU_RECOVERY_FILE=/dev/shm/backup-tofu-recovery-REPLACE/errored.tfstate
```

Keep the RAM copy until the encrypted state is verified and a new plan
accounts for all resources already created. If publication failed after
the local commit, compare local and remote history before retrying the push.

**MetalLB webhook refused the connection.** Helm can roll back
`backup-metallb-config` while the controller starts. Wait for the webhook
endpoints, then run `make -C clusters/backup tofu-plan` against the local
state. Retry only if the plan shows the expected remaining resources,
including Traefik if still pending.

```zsh
kubectl -n metallb-system get deployments,pods,services,endpointslices
```

**Certificate or metrics checks failed.** Preserve existing CRDs and
certificates. Inspect rollout events, issuers, CA injection, the APIService
CA bundle and the Metrics Server Service and Deployment before retrying.

```zsh
kubectl -n cert-manager get deployments,pods,jobs
kubectl -n cert-manager get events --sort-by=.metadata.creationTimestamp
kubectl get issuers.cert-manager.io -A
kubectl get clusterissuers.cert-manager.io
kubectl -n kube-system describe issuer.cert-manager.io/metrics-server-issuer certificate.cert-manager.io/metrics-server
kubectl describe apiservice/v1beta1.metrics.k8s.io
kubectl -n kube-system get deployment,service -l app.kubernetes.io/instance=metrics-server
```

## Garage storage design

Backup uses the same OpenEBS ZFS LocalPV release
and Talos integration as Trust, scoped to `backup-cp1`. The non-default
[`backup-zfs-retain` StorageClass](../../../../clusters/backup/tofu/zfs-localpv.tf)
uses `poolname=backup-data`, `fstype=zfs`, `compression=lz4`,
`WaitForFirstConsumer`, and `Retain`. LocalPV provisioned
a child ZFS filesystem per claim, each inheriting encryption
from `backup-data`. Pool creation and repair remain manual.
[OpenEBS StorageClass parameters](https://openebs.io/docs/user-guides/local-storage-user-guide/local-pv-zfs/configuration/zfs-storageclass-parameters)

The [Backup workload root](../../../../clusters/backup/tofu-workload/garage.tf)
owns two standalone `ReadWriteOnce` claims and passes their names to Helm.
Each can grow independently. OpenTofu sets `wait_until_bound = false` on
both claims so Helm can create the pod that triggers [volume binding](https://kubernetes.io/docs/concepts/storage/storage-classes/#volume-binding-mode).
Both claims can be Pending until Kubernetes schedules that pod.

| Claim | Mount in Garage | Initial request | Contents |
| --- | --- | ---: | --- |
| `garage-meta` | `/mnt/meta` | `64Gi` | Node identity, bucket and key metadata, and the object index |
| `garage-data` | `/mnt/data` | `5Ti` | Object blocks |

Keep at least 20% headroom on `backup-data` when sizing Garage. On 2026-12-18
the [ZFS report](#inspect-zfs-storage) showed 7.14 TiB available on the
dataset. Budgeting both requests in full leaves 2.08 TiB (29.1%) of that
space. Both [bound claims](#garage-deployment-and-persistence-results)
use quotas without reservations. Account for other pool usage before
increasing either quota.

Count metadata snapshots when sizing the metadata claim if snapshots are
enabled. Base the Garage node layout on the space available to the data
claim. Garage recommends fast metadata storage. This layout puts both
datasets on the same node and HDD mirror. The persistence test did not
measure metadata performance under a backup workload.
[Garage v2.4.1 storage settings](https://github.com/deuxfleurs-org/garage/blob/v2.4.1/doc/book/reference-manual/configuration.md#metadata_dir-metadata_dir)

Scaling down or uninstalling the Garage release leaves both claims in place.
OpenTofu's `prevent_destroy` guards each PVC while its resource block remains
in the configuration. Preserve those blocks and the namespace. The
[Retain policy](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#retain)
keeps the PV and dataset after claim deletion.

### Recover Garage bindings

**Untested after loss of Kubernetes state.** Keep Garage stopped. With
`backup-data` unlocked and ZFS LocalPV running, match both datasets to
the [recorded PV names and CSI handles](#garage-deployment-and-persistence-results).
Recreate only missing OpenEBS `ZFSVolume` and retained PV objects for those
datasets. Pre-bind the `garage-meta` and `garage-data` claims in the
`garage` namespace to their respective original PVs.

Confirm both claims are bound and reconcile them with the recovered
OpenTofu workload state. Stop if either dataset is uncertain or the plan
would provision fresh storage. Empty metadata can create a different
Garage node. After restart,
[verify the original node ID and data](#verify-the-garage-server).

### Growing Garage storage

The infrastructure root sets `allow_volume_expansion = true` on
`backup-zfs-retain`. Enabling [OpenEBS volume expansion](https://openebs.io/docs/main/user-guides/local-storage-user-guide/local-pv-zfs/advanced-operations/zfs-resize)
does not allocate space or resize any claim.

1. Run `make -C clusters/backup zfs-status`. Check the mirror's health and
   account for snapshots and other datasets. If the proposed increase
   would leave less than 20% headroom, expand the pool manually first
   and recheck its health and capacity.
2. Increase only the affected PVC request in the workload root. Review the
   workload plan for an in-place increase. Stop if it would replace a claim.
3. After applying, verify the PVC capacity and available space at the
   corresponding mount. Confirm the original PV and dataset are still in use.
4. Check `/garage layout show` inside the pod. Expanding a PVC does not
   update the initial Garage layout. Before applying a new layout version,
   remove `--single-node` from the StatefulSet command and roll out that
   change with the existing metadata. [Garage v2.4.1 refuses to start in
   single-node mode after layout version 1](https://github.com/deuxfleurs-org/garage/blob/v2.4.1/src/garage/server.rs#L184-L221).

## Prepare the Backup workload root

[Garage and Headlamp share one OpenTofu root](../../../../clusters/backup/tofu-workload/).
Finish [Backup infrastructure](#deploy-backup-infrastructure) first.
Use the operator workstation on the LAN, from the repository root.
Keep one writer on `../homelab-opentofu-state` on `main`. Resolve pending
recovery or unpublished state before pulling.

On a rebuild, recover `backup-workload.tfstate` and its
[wrapped key](../../../../secrets/yubikey.md#opentofu-state-keys). Check the key
with `make -C clusters/backup tofu-workload-key-verify`. Restore [OpenBao](../../../../runbooks/trust-openbao-restore.md)
after data loss and [recover the original Garage volumes](#recover-garage-bindings)
before starting Garage. Stop if existing state, keys or bindings are missing.

**First enrollment only.** For a new root without previous state or key,
run `make -C clusters/backup tofu-workload-key-enroll`. Touch the YubiKey
for wrapping and independent recovery. Push the record in the private
submodule and the updated parent pin before use. If interrupted after
writing the record, verify it with `tofu-workload-key-verify`.

<a name="prepare-garage-https"></a>

### Check DNS and OpenBao from Backup

Point both UniFi A records at `10.10.0.210`. In a [Backup admin shell](#open-an-admin-shell),
confirm the gateway and workstation return that address and TCP 443 connects.

```zsh
(
  set -e
  for host in s3.k8s-aux.simlun.se headlamp-backup.k8s-aux.simlun.se
  do
    dig +short @10.10.0.1 "$host" A
    getent ahostsv4 "$host"
    nc -vz -w 5 "$host" 443
  done
  make -C clusters/backup eso-preflight
)
```

The temporary pod in `default` must resolve `bao.k8s-aux.simlun.se` to
`10.10.0.200`, verify HTTPS and find OpenBao initialized and unsealed.
It uses no service account token or OpenBao login. If interrupted, check
the printed pod name in `default`. The pod has a 90-second deadline.

### Enroll Backup's public signing keys

Review the advertised JWKS URI. Compare the issuer and RS256 key IDs with the
[public issuer record](../../../../clusters/backup/openbao/jwt-issuer.json).
Expect `https://10.10.0.15:6443`. Skip enrollment if the keys match.
For first enrollment, a verified rebuild or [planned rotation](../../../../runbooks/trust-workload-secrets.md#backup-eso-reader-access),
read the current public keys through the authenticated Backup API.

```zsh
make -C clusters/backup eso-issuer-enroll &&
  git diff -- clusters/backup/openbao/jwt-issuer.json
```

The command replaces the local record only. Review the issuer and every
key ID before committing. Investigate unexpected changes. Keep old and
new valid keys overlapping during rotation.

### Review Backup reader access

Keep the Backup shell open. In a separate [Trust admin shell](02-trust.md#open-an-admin-shell)
with OpenBao unsealed, [list the inventory and preview reader changes](../../../../runbooks/trust-workload-secrets.md#deploy-and-bootstrap).
Pause before bootstrap to compare the preview with the
[consumer inventory](../../../../clusters/backup/openbao/consumers.json).

| SecretStore and JWT role | Service account | Read access under `workload-kv/backup/` |
| --- | --- | --- |
| `garage-tls` | `garage/garage-tls-reader` | [`garage/tls`](../../../../secrets/openbao/workload-kv/backup/garage/tls.yaml) |
| `garage-server` | `garage/garage-server-reader` | [`garage/rpc-secret`](../../../../secrets/openbao/workload-kv/backup/garage/rpc-secret.yaml) and [`garage/admin-token`](../../../../secrets/openbao/workload-kv/backup/garage/admin-token.yaml) |
| `headlamp-tls` | `headlamp/headlamp-tls-reader` | [`headlamp/tls`](../../../../secrets/openbao/workload-kv/backup/headlamp/tls.yaml) |

Check the `backup-eso` JWT mount, issuer keys and `backup-eso-<role>`
audiences. Each [namespaced RoleBinding](../../../../clusters/common/helm/charts/openbao-readers/)
grants the ESO controller permission to request tokens for just that reader.
Token automounting is disabled on all three reader accounts.
The [Trust workload root](../../../../clusters/trust/tofu-workload/certificate-factory.tf)
owns a namespace and release per publisher, `cert-backup-garage` and
`cert-backup-headlamp`. [Review the Trust workload plan](trust-openbao.md#plan-and-apply)
before changing grants. Expect zero preview operations and an empty plan
on a current installation. Stop on unrelated changes, replacements or deletions.

### Publish both certificates from Trust

Review the [operator policies](../../../../runbooks/trust-workload-secrets.md#inventory-policies)
and publisher policies even with an empty reader preview.
On first setup, after a restore or when grants change, [reconcile access](../../../../runbooks/trust-workload-secrets.md#reconcile-reviewed-grants).
Bootstrap verifies the resulting reader grants against the inventory.

[Apply once](trust-openbao.md#apply-the-reviewed-changes) if the publishers
need deployment or changes. Skip apply and state publication for an empty
plan. Return here for the Backup checks.
Allow DNS-01 issuance and [ESO publication](trust-cert-manager.md#publish-the-garage-certificate)
to finish. Expect [11/11 checks](02-trust.md#smoke-test-the-running-installation),
including both publishers and the scheduled backup and restore Jobs.

```zsh
make -C clusters/trust smoke-test-workload
```

### Provision Garage server secrets

Run `make -C secrets check` and touch the YubiKey when prompted. The check
exits nonzero for missing entries. Both TLS entries must be `PRESENT`.
For missing certificates, [check the publishers](#troubleshoot-workload-delivery).
Stop on `RECOVER` or `ERROR`. Never regenerate a previously used credential.
The static admin token has full access and no expiry. Keep both values internal.

| OpenBao entry | Generated value | Backup Secret and field |
| --- | --- | --- |
| `garage/rpc-secret` | 32 random bytes, hex | `garage-rpc-secret` / `rpcSecret` |
| `garage/admin-token` | 32 random bytes, base64url | `garage-admin-token` / `adminToken` |

Skip seeding if both entries are present. For first creation only, review
**every** missing path before running [seed](../../../../runbooks/trust-workload-secrets.md#check-and-seed).
It creates eligible entries across the entire inventory. If interrupted,
check again before retrying.

```zsh
make -C secrets seed && make -C secrets check
```

Require all entries `PRESENT`. If the Trust apply changed state, [check
the repeat plan and publish Trust state](trust-openbao.md#publish-encrypted-workload-state).

## Deploy Backup workloads

After [preparing both workloads](#prepare-the-backup-workload-root), return
to the [Backup admin shell](#open-an-admin-shell). Start a new one if it expired.
Plan and apply each require a YubiKey touch for the workload state key.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-workload-plan
```

For a first deployment with new workload state, expect **eight additions**. Review
both namespaces, their [reader releases](../../../../clusters/backup/tofu-workload/openbao-readers.tf),
the two [retained claims](#garage-storage-design) and both application releases.

| Release | What to check |
| --- | --- |
| [Garage](../../../../clusters/backup/tofu-workload/garage.tf) | One [StatefulSet replica](../../../../clusters/backup/helm/charts/garage/templates/statefulset.yaml) with `--single-node`, both original mounts and the pinned image. Traefik routes S3 only to `garage:3900`. Keep RPC and administration on loopback. |
| [Headlamp](../../../../clusters/backup/tofu-workload/headlamp.tf) | Pinned image, `backup` context and [viewer bindings](../../../../clusters/common/helm/values/headlamp-viewer.yaml). [Traefik terminates TLS](../../../../clusters/backup/helm/values/workloads/headlamp.yaml) and forwards HTTP to `headlamp:80`. |

Stop on unexpected changes, replacements or deletions. Never accept new
claims for existing Garage data. Empty metadata can initialize a different
node. If the plan is empty, skip apply and publication. Otherwise review
the fresh plan at the confirmation prompt.

```zsh
make -C clusters/backup tofu-workload-apply
```

### Verify Backup workloads

Wait for the four ExternalSecrets, then verify both applications from the LAN.

```zsh
kubectl -n garage wait --for=condition=Ready --timeout=5m \
  externalsecret.external-secrets.io/garage-tls \
  externalsecret.external-secrets.io/garage-rpc-secret \
  externalsecret.external-secrets.io/garage-admin-token &&
  kubectl -n headlamp wait --for=condition=Ready --timeout=5m \
    externalsecret.external-secrets.io/headlamp-tls &&
  make -C clusters/backup smoke-test-workload
```

Expect 17/17 checks. The suite inspects reader grants, stores and sync
status without retrieving Secret values. It checks Garage storage, both
rollouts, Services, HTTPS routes and viewer permissions including node
metrics. Expect anonymous S3 `GET /` to return 403 with `AccessDenied`
and region `garage`, and Headlamp to return 200.

### Verify both HTTPS certificates

Compare each public leaf in the synced Secret with the certificate Traefik
serves. Stop on a chain, hostname or fingerprint mismatch.

```zsh
(
  set -e -o pipefail
  for app in garage headlamp
  do
    case "$app" in
      garage) host=s3.k8s-aux.simlun.se ;;
      headlamp) host=headlamp-backup.k8s-aux.simlun.se ;;
    esac
    kubectl -n "$app" get ingress "$app"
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

### Verify the Garage server

In a [Backup admin shell](#open-an-admin-shell), inspect the live node,
the layout and the two bindings. Record the node ID, PV names, CSI volume
handles and matching datasets for recovery.

```zsh
kubectl -n garage get statefulset,pod,service,pvc &&
  kubectl -n garage exec garage-0 -- /garage node id --quiet &&
  kubectl -n garage exec garage-0 -- /garage status &&
  kubectl -n garage exec garage-0 -- /garage layout show &&
  kubectl get pv -o custom-columns='CLAIM:.spec.claimRef.name,PV:.metadata.name,DRIVER:.spec.csi.driver,HANDLE:.spec.csi.volumeHandle,RECLAIM:.spec.persistentVolumeReclaimPolicy' &&
  make -C clusters/backup zfs-status
```

Expect one healthy node, layout version 1 on first install, and capacity
consistent with the `5Ti` data mount. Stop if Garage reports a fallback
capacity or the whole mirror. Check for two retained LocalPV volumes.
The ZFS report shows key availability. Separately verify that both child
datasets report `encryptionroot=backup-data`, `encryption=aes-256-gcm`
and `keystatus=available` using the Talos maintenance container.

For initial acceptance, port-forward the S3 Service to workstation
loopback. Use a disposable bucket and a short-lived key with read and
write access only to that bucket. Keep credentials in memory and out of
terminal output, history and files. Upload a random 1 MiB object and
record its SHA-256. Replace only the pod, wait for readiness and reconnect
the port-forward. Verify the same node ID, both original PVs and an
identical download checksum. This exercises writes to both mounts.
Remove the object, key and bucket and close the port-forward.

### Verify Garage HTTPS

Check [both certificates](#verify-both-https-certificates) first.
Preserve the Host header and request path through [Traefik](../../../../clusters/backup/helm/charts/garage/templates/ingress.yaml).
Avoid buffering middleware on signed requests.

For signed acceptance, use `make python` with boto3 and a disposable bucket
and short-lived read/write key as in the [internal test](#verify-the-garage-server).
Use `https://s3.k8s-aux.simlun.se`, SigV4, path-style addressing and region
`garage`. Keep TLS and checksum verification enabled. Verify a 1 MiB object
and a 17 MiB multipart object with 8 MiB parts. Include a nested key with
a space, plus sign and non-ASCII text. Compare the byte count and SHA-256
of each download to its original. Remove the objects, key and bucket.

- Use `upload_fileobj` and `download_fileobj` with an 8 MiB multipart
  threshold and chunk size for this test. In an isolated rehearsal,
  Garage v2.4.1 returned the composite CRC32 for a multipart object.
  A single boto3 1.45.5 `get_object` read raised `FlexibleChecksumError`
  both directly and through Traefik. Ranged downloads matched the original
  bytes. Test each backup client's upload and restore behavior before use.
- Allow each part to finish within Traefik's default
  [60-second request read timeout](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/#opt-transport-respondingTimeouts-readTimeout).
  Avoid repeated slashes and standalone `.` or `..` path segments in keys.
  [Path sanitization](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/#sanitizepath)
  can change the signed path.

### Verify the Backup Headlamp certificate and login

Only after [checking the served certificate](#verify-both-https-certificates),
use the viewer account to verify the UI.

Open [Backup Headlamp](https://headlamp-backup.k8s-aux.simlun.se/).
Copy a one-hour token for the [shared viewer](../../../../clusters/common/helm/values/headlamp-viewer.yaml)
directly to the clipboard. Keep it out of terminal output and logs.

```zsh
make -s --no-print-directory -C clusters/backup headlamp-login-token | pbcopy
```

Sign in, clear the clipboard and confirm the `backup` context shows
`backup-cp1` and Garage workloads. Check CPU and memory usage on the Nodes page.

### Publish Backup workload state

If the Backup apply changed state and both applications passed verification,
run `make -C clusters/backup tofu-workload-plan` again. Require zero changes
before publishing the encrypted `backup-workload.tfstate` to private `main`.

```zsh
make -C clusters/backup tofu-workload-state-publish
```

### Troubleshoot workload delivery

**Partial apply.** Inspect the local encrypted state before retrying. If
OpenTofu retained `errored.tfstate`, keep the workstation running and
recover before another pull, plan or apply. Use the exact RAM path printed
by the helper. For Trust follow [Trust workload state recovery](trust-openbao.md#recover-workload-state).
For Backup run the following.

```zsh
make -C clusters/backup tofu-workload-state-recover \
  TOFU_RECOVERY_FILE=/dev/shm/backup-tofu-workload-recovery-REPLACE/errored.tfstate
```

Keep the RAM copy until the encrypted state is verified and the plan
accounts for the partial apply. After a failed push, inspect private Git
history before retrying. If a session expired after apply, open a fresh
shell and resume verification. If Helm rolled Garage back, inspect pod
events and [check the retained claims](#garage-deployment-and-persistence-results)
before retrying. They may already contain data.

**Sync or routing failure.** In the Backup shell, inspect the rollout,
stores, ExternalSecrets and routing without printing Secret contents.

```zsh
kubectl -n garage get statefulset,pod,pvc,service,ingress,secretstore,externalsecret
kubectl -n garage get events --sort-by=.metadata.creationTimestamp
kubectl -n headlamp get deployment,service,ingress,secretstore,externalsecret
```

For failed JWT login, check the [issuer and reader grants](../../../../runbooks/trust-workload-secrets.md#backup-eso-reader-access).
ESO refreshes every five minutes. It copies each certificate and key from
the same KV revision. Deleting the ExternalSecret removes its owned Secret.
After authorized rotation of either [Garage server credential](../../../../clusters/backup/helm/charts/garage/templates/server-secrets.yaml),
confirm ESO has synced it before restarting the pod to reload its environment.

**Missing or stale certificate.** In the Trust shell, check both publishers.

```zsh
for publisher in cert-backup-garage cert-backup-headlamp
do
  kubectl -n "$publisher" get certificates.cert-manager.io,secretstores.external-secrets.io,pushsecrets.external-secrets.io
done
```

Restore publisher access and let cert-manager reissue lost certificates.
Seeding skips certificates. Confirm delivery to OpenBao and refresh on
Backup, then [repeat the comparison](#verify-both-https-certificates).
Traefik reads the synced Secrets directly.

## Backup workload results

The original rollout was incremental. On 2026-12-20 the operator reported
17/17 workload checks, 34/34 combined checks and an empty workload plan.
A fresh combined installation remains untested.

### Publisher and reader verification

Trust published both certificates to OpenBao. Backup verified the
three reader grants and all four ExternalSecrets. Both Garage server
entries were first seeded on 2026-12-18. On 2026-12-19 Trust verified
both publishers and all seven OpenBao entries.

### Garage deployment and persistence results

On 2026-12-19, Garage v2.4.1 reported one healthy node on `backup-cp1`
with layout version 1, zone `dc1` and 5.0 TiB usable capacity. The node ID
was `f09fdf5041f6e580fb6a991afcbf305db9226ad2e089e4b0e3b5b05676246128`.
Use these bindings when checking recovery. Each PV name equals its
`zfs.csi.openebs.io` volume handle. Both PVs have reclaim policy `Retain`.

| Claim | PV name and CSI handle | Mounted ZFS dataset | Quota |
| --- | --- | --- | ---: |
| `garage-meta` | `pvc-64780596-17e5-4b32-bd0f-cd5e3525ed31` | `backup-data/pvc-64780596-17e5-4b32-bd0f-cd5e3525ed31` | 64 GiB |
| `garage-data` | `pvc-49221ec8-d481-4e1b-8408-ce4ac64c87e6` | `backup-data/pvc-49221ec8-d481-4e1b-8408-ce4ac64c87e6` | 5 TiB |

The mirror was online with no known data errors. Both datasets reported
`encryptionroot=backup-data`, `encryption=aes-256-gcm`, `keystatus=available`
and `compression=lz4`. Both had `reservation`, `refreservation` and
`refquota` set to `none`.

On 2026-12-19 a 1 MiB object survived pod replacement with the same SHA-256,
node ID, PVC and PV UIDs and CSI handles.

### Garage HTTPS results

On 2026-12-19 the served certificate matched Backup and Trust. Signed
1 MiB and 17 MiB transfers passed with disposable data and a ranged
multipart download. [Real client restores](../../../../docs/backup-and-restore.md#other-backup-coverage)
and recovery after mirror loss remain untested.

### Backup Headlamp results

On 2026-12-19 HTTPS returned 200, the served certificate matched the
synced Secret and viewer login showed `backup-cp1` and both applications.
The operator verified node CPU and memory usage on 2026-12-20.

## Reconcile the running Talos configuration

After editing [native patches](../../../../clusters/backup/talos/patches/), run
`make -C clusters/backup render` and commit the regenerated public bundle
with its sources. For a running node, preview the full configuration.

```zsh
make -C clusters/backup config-preview
```

Check the reported fields against the intended change. The helper checks
the rendered bundle, UUID and MD system disk, generates the full machine
configuration in memory and requests a no-reboot dry run. Investigate
unexpected differences. Only after review, apply and verify health.

```zsh
make -C clusters/backup config-apply &&
  make -C clusters/backup cluster-health
```

Require no remaining differences. Run the [appropriate smoke suite](#smoke-test-the-running-installation)
once its root is deployed. Use a fresh session to check a change to the
[Kubernetes admin certificate lifetime](../../../../docs/security/security.md#kubernetes-admin-certificates).

### Recover a boot waiting on the ZFS service

The [ZFS service](https://github.com/siderolabs/extensions/blob/v1.14.8/storage/zfs/zfs-service.yaml)
waits for `/dev/zfs`. If boot stalls at `startAllServices` on
`ext-zfs-service`, check the console and Talos API. If the machine config
lacks `KernelModuleConfig` for `zfs`, [preview and reconcile](#reconcile-the-running-talos-configuration)
when the API is reachable. If unreachable, capture the console and client
output before another reboot. After an interrupted upgrade, check the
release record and follow the [upgrade procedure](#upgrade-talos) to
verify and record the running image.

## Upgrade Talos

Use the [shared upgrade procedure](../../../../runbooks/talos-upgrade.md) for
an actual release or schematic change. Backup's [upgrade profile](../../../../clusters/backup/talos/upgrade.yaml)
requires ZFS. Keep the Trust KMS adapter available through the reboot.
Review and commit the updated [install record](../../../../clusters/backup/talos/release.json)
after verification.

### Refresh the maintenance ISO pin

Only when changing the maintenance assets, register the public schematic
and verify the amd64 installer manifest at the [tool version](../../../../clusters/backup/versions.yaml).

```zsh
make -C clusters/backup installer-image SCHEMATIC=talos/backup-cp1.schematic.yaml
```

Commit the regenerated `.id` and `.amd64.image` files and refresh the
[ISO checksum](../../../../clusters/backup/talos/backup-cp1.schematic.amd64.iso.sha256).
The maintenance media and installed release have separate pins.

## Identify the existing ZFS pool

For disks of unknown provenance, keep them off the ZFS-enabled Backup
node. With automatic import disabled on a Linux workstation running
OpenZFS, attach only the two verified Seagate enclosures. This scan
lists candidate pools without importing them.

```zsh
sudo zpool import \
  -d /dev/disk/by-id/usb-Seagate_Expansion_HDD_00000000NAC6HP6W-0:0-part1 \
  -d /dev/disk/by-id/usb-Seagate_Expansion_SW_00000000NAC85XEH-0:0-part1
```

A missing result does not prove that the disks are blank. Preserve any
pool until its identity and disposition are known. For the original
`backup-data` mirror, [follow the recovery path](#reuse-the-existing-backup-data-mirror).

## Commission new Backup storage

**Only for first creation on two confirmed blank disks.** The current
Seagates already hold `backup-data`. On a rebuild [reuse the original
mirror](#reuse-the-existing-backup-data-mirror) and skip this section.

Check the [live disk inventory](#inventory-the-data-disks). Both assigned
disks must have no signatures or child partitions. Stop if anything is
present and [identify the pool](#identify-the-existing-zfs-pool) before
deciding how to handle the disks.

### Enroll the Backup ZFS key

Only for a new pool without a prior key, run
`make -C clusters/backup zfs-key-enroll` with the private submodule on
up-to-date `main`. Touch the YubiKey twice for wrapping and independent
recovery of the 32-byte key. If a record exists or enrollment was
interrupted, run `make -C clusters/backup zfs-key-verify` and establish
which pool the record belongs to before continuing.

Push `backup-data-zfs-r1.json` in the private submodule and the updated
parent pin. Run `make -C clusters/backup zfs-key-install` and require
[successful key delivery](#install-the-backup-zfs-key).

### Create the encrypted Backup data mirror

Keep both blank disks connected. The manual creation target verifies
the node UUID, both exact links, capacities and absence of partitions
or signatures. It rechecks the mappings and key on the node before
creating the `ashift=12` mirror with `aes-256-gcm`, `mountpoint=none`
and the local raw key.

```zsh
make -C clusters/backup zfs-pool-create &&
  make -C clusters/backup zfs-status
```

Require both members online without errors and the key available. If
interrupted, inspect `zfs-status` and `storage-inventory` before any retry.
With Trust available and the console visible, test automatic import.

```zsh
make -C clusters/backup reboot
```

The target checks the node UUID and waits for a new boot. If the connection
drops, check the console before requesting another reboot. [Verify the
mirror and encryption](#verify-the-backup-data-mirror-after-reboot) before
deploying infrastructure.

## Clear the old data disk signatures

**Destructive exception for discarded media only.** The 2026-12-11
approval covered only the original wipe. Never use this target
on the existing `backup-data` mirror or to resolve a failed import.
It wipes both assigned Seagates without asking for confirmation.

<details>
<summary>Show the manual wipe procedure for separately approved media</summary>

Only after explicit approval to discard the current contents of both
identified disks, verify the [live inventory](#inventory-the-data-disks)
again. Keep both enclosures connected. Talos clears partition signatures
first, then whole-disk signatures.

```zsh
make -C clusters/backup storage-wipe &&
  make -C clusters/backup storage-inventory
```

If interrupted, inspect the inventory before retrying. Require both disks
free of signatures and child partitions before [first commissioning](#commission-new-backup-storage).

</details>
