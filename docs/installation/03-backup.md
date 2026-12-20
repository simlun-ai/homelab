# 03 - Backup

The first milestone was a cold boot of `backup-cp1` with encrypted `STATE` and
`EPHEMERAL` unlocked through [Trust's KMS adapter](trust-talos-kms.md).
The [post-recovery KMS check](#verify-backup-kms-after-trust-recovery) passed.
Kubernetes is bootstrapped and healthy. The [encrypted data mirror](#create-the-encrypted-backup-data-mirror)
is online and unlocked. A [controlled reboot](#verify-the-backup-data-mirror-after-reboot)
verified automatic pool import and key availability.
[Backup infrastructure](#deploy-backup-infrastructure) provides storage,
ingress, secret delivery and metrics. [Garage and Headlamp](#prepare-the-backup-workload-root)
share one workload root. The operator [verified](#backup-workload-results)
persistence, signed S3 transfers, HTTPS, viewer login and node metrics.

## Open an admin shell

For repeated commands on a running Backup cluster, use the Linux
operator workstation with the wrapped identity checked out. Run these
commands directly in a terminal from the repository root.

```zsh
make python-tools
make -C clusters/backup tools
make -C clusters/backup admin-session
```

Touch the YubiKey once. When the prompt shows `[backup,7h59m]` or a
similar countdown, check the selected node.

```sh
kubectl get nodes
talosctl version
```

Expect `backup-cp1` and no further touches for these commands. Choose the
[smoke suite](#smoke-test-the-running-installation) for the installed roots. Use a
separate terminal for another cluster. Type `exit` to remove this session's
credentials. Your shell's normal history settings apply.
See [interactive admin sessions](../security/security.md#interactive-admin-sessions)
for Bash and Zsh selection, expiry and separate authorization.

**Verified 2026-12-16.** Both native commands reached `backup-cp1` in
Bash and 16/16 smoke checks passed. The shared `kubectl` Make target
also reached `backup-cp1`. After exit, the temporary directory was gone
and standalone access required a new YubiKey touch.

## Review and validate the config

The [rendered bundle](../../clusters/backup/talos/rendered/backup-cp1.yaml) uses the two
exact OS disk links in the [Backup inventory](../inventory.md#backup) as RAID1
members and targets the named array for installation. Review the live Talos
disk identities against the bundle before installing. The two Seagate drives
are reserved for the manually managed data mirror.

Edit the native [patch sources](../../clusters/backup/talos/patches/), run
`make -C clusters/backup render`, and commit the regenerated bundle with
the sources. `make -C clusters/backup check-rendered` verifies that the
bundle matches the patches.

From the operator workstation, install Backup's checksum-verified
`talosctl` and `kubectl`, then validate the configuration offline:

```sh
make -C clusters/backup tools
make -C clusters/backup validate
```

Validation uses disposable credentials in a pipe and checks the rendered bundle
with its pinned installer reference. The planned single-node Kubernetes API
endpoint is `https://10.10.0.15:6443`.

## Prepare the boot assets

Use the public [maintenance schematic](../../clusters/backup/talos/backup-cp1.schematic.yaml)
for the amd64 ISO and its matching installer artifact. It configures static networking
before Talos opens `STATE`. Early DNS uses the gateway, and Talos defaults to
`time.cloudflare.com` for time synchronization.

When updating Backup's maintenance boot assets, use Make to register the
public YAML and verify the amd64 installer manifest at the `versions.yaml`
pin. Commit the regenerated `.id` and `.amd64.image` files and refresh the
[ISO checksum](../../clusters/backup/talos/backup-cp1.schematic.amd64.iso.sha256).
Backup pins v1.14.8 for the maintenance ISO and workstation client. The
full install config reads its installer version and digest from the last
verified boot in [`talos/release.json`](../../clusters/backup/talos/release.json).
The upgrade target refreshes that record after verification.

```sh
make -C clusters/backup installer-image SCHEMATIC=talos/backup-cp1.schematic.yaml
```

From the repository root, write the pinned ISO to an unmounted installer USB
disk. Replace `/dev/sda` with the selected whole USB disk.

```sh
make -C clusters/backup iso-write DEVICE=/dev/sda
```

The target uses Backup's schematic ID and Talos version pin. It writes
`clusters/backup/boot/metal-amd64.iso` after verifying its SHA-256, or
reuses the local ISO if it already matches. It then uses `sudo` to clear
existing disk signatures, overwrite the USB and verify the bytes read back.
Use `make -C clusters/backup iso` for download and checksum verification alone.

The checksum was computed from the downloaded Factory ISO. Both the ISO and
the pinned amd64 installer contain the early `ip=` argument and the
[USB storage quirk for the Intenso SSD](../inventory.md#backup). Talos pulls
that installer during installation.
On subsequent boots, Talos loads the installed boot image from disk.

## Enroll and validate the Backup identity

On the workstation, initialize and update the private `secrets/wrapped`
submodule, then prepare the pinned workstation Python environment:

```sh
make python-tools
make -C clusters/backup secrets-init
```

Touch the YubiKey when prompted. The target generates the Backup Talos
authority once and wraps it as `secrets/wrapped/backup-talos-bootstrap.json`
under `homelab/v1/backup/talos/bootstrap/r1`. If the record already exists,
continue with validation using that record. Publish the ciphertext in the
private submodule and commit its updated pointer before installing.

```sh
make -C clusters/backup install-config-validate
```

This recovers the same identity with the YubiKey and validates the complete
machine config offline. It keeps the recovered identity and the assembled
config in memory. Expect native strict metal validation to pass.

## First encrypted boot

1. Boot the verified Factory ISO from USB in UEFI mode. Wait for maintenance mode at
   `10.10.0.15` and keep the console visible.
2. From the workstation, run `make -C clusters/backup install-config-apply`
   only when ready to write the two assigned OS disks. The helper recovers
   and validates the same in-memory config, checks the maintenance UUID
   against the verified value from hardware discovery, and verifies both RAID members by their
   exact disk links before sending the config.
3. Watch the console for installation completion. If the apply is interrupted,
   check the console before retrying. Remove the USB stick and cold-boot from
   the installed mirror once installation completes.
4. Check the console for static addressing, DNS, time sync, and KMS unlock.
   From the workstation, run `make -C clusters/backup install-status` with the
   YubiKey. It issues a fresh in-memory Talos client and verifies that
   `STATE` and `EPHEMERAL` are both `ready` with LUKS2 reported.
   Record the outcome here.

| Check | Status |
| --- | --- |
| Hardware discovery | [Verified in maintenance mode](../inventory.md#backup). |
| Trust KMS deployment | [Adapter](trust-talos-kms.md#deploy-the-adapter) deployed and encrypted workload state published. |
| Public Talos config | Strict metal-mode validation passed and Talos accepted the configuration. |
| Factory ISO and installer | ISO downloaded and checksum recorded. Installer pinned by amd64 manifest digest. |
| Wrapped Talos identity and production config | Identity wrapped and recovered with the YubiKey. Strict validation passed. Ciphertext published at private commit `ccaa18e` and [pinned in homelab](https://github.com/simlun-ai/homelab/commit/4a52fe8). |
| Installation and first encrypted cold boot | Verified 2026-11-28 using boot assets from [`4d4754f`](https://github.com/simlun-ai/homelab/commit/4d4754f5a5028fb65c1b1c20892b0be3166b30c4). After a clean ACPI shutdown, `backup-cp1` booted in UEFI mode with the installer USB removed. `make -C clusters/backup install-status` reached `10.10.0.15` and reported `STATE: ready (LUKS2)` and `EPHEMERAL: ready (LUKS2)` with Trust KMS configured for both. |

## Verify Backup KMS after Trust recovery

The [Trust recovery exercise](02-trust.md#clean-reinstall-and-openbao-recovery)
verified Transit v1 and the live adapter endpoint. At the next controlled
cold boot of `backup-cp1`, boot from the installed mirror with the installer
USB removed. Check the console for KMS unlock, then run:

```sh
make -C clusters/backup install-status
```

Expect `STATE: ready (LUKS2)` and `EPHEMERAL: ready (LUKS2)`. Record the
result before proceeding to Kubernetes bootstrap.

**Result (2026-12-11):** After the operator cold-booted `backup-cp1`,
`make -C clusters/backup install-status` completed using the pinned
`talosctl` v1.14.5 and reported `STATE: ready (LUKS2)` and
`EPHEMERAL: ready (LUKS2)`. Both system volumes unlocked through the
recovered Trust KMS adapter.

## Smoke test the running installation

From the operator workstation on the Backup LAN, use the [scoped Talos
client](#review-and-validate-the-config) and the [workstation Python environment and wrapped
Backup identity](#enroll-and-validate-the-backup-identity). The suite reuses
an active Backup session. Otherwise, touch the YubiKey when prompted.

| When to run | Command | Coverage |
| --- | --- | --- |
| After the infrastructure root is ready | `make -C clusters/backup smoke-test-infrastructure` | 17 checks covering Talos, Kubernetes, encrypted storage, LocalPV, MetalLB, Traefik, ESO, cert-manager and Metrics Server. |
| After the workload root is ready | `make -C clusters/backup smoke-test-workload` | 17 checks covering OpenBao readers, secret delivery, Garage, Headlamp and viewer access to metrics. |
| Routine verification | `make -C clusters/backup smoke-test` | All 34 checks in one session with one summary. |

Each read-only check reports pass or fail. A failure returns a nonzero exit
status. Both Garage and Headlamp must be deployed for the workload suite.

**Result (2026-12-11):** All six checks passed on the post-recovery boot.
The authenticated hardware UUID, running Talos version, and boot schematic
matched the install record. The OS RAID1 mirror was healthy, and both
encrypted system volumes were ready.

## Inspect ZFS storage

Run the read-only report from the operator workstation. Outside a Backup
admin session, touch the YubiKey for the Talos identity.

```zsh
make -C clusters/backup zfs-status
```

This uses the [same report as Trust](02-trust.md#inspect-zfs-storage) and
queries all imported pools on Backup. It prints raw OpenZFS output first,
then summarizes pool health and capacity, filesystems, volumes, and snapshots.

## Bootstrap Kubernetes

On the operator workstation, run the bootstrap target once for a fresh
Backup installation with empty etcd. Use the existing wrapped Backup
identity and touch the YubiKey when prompted. The target verifies the
enrolled hardware UUID at `10.10.0.15` before requesting bootstrap.

```sh
make -C clusters/backup bootstrap
```

After Talos accepts the request, run the read-only health check. If the
bootstrap command timed out or was interrupted, use this check to determine
whether Kubernetes came up before considering another bootstrap attempt.

```sh
make -C clusters/backup cluster-health
```

Talos checks etcd and Kubernetes readiness for up to five minutes. Record
the result before commissioning the encrypted data mirror.

**Result (2026-12-11):** Talos accepted bootstrap for `backup-cp1`. The
health check completed successfully after etcd, the control plane, the node,
kube-proxy, and CoreDNS came online. Talos also confirmed node schedulability.

## Inventory the data disks

From the operator workstation on the Backup LAN, run the read-only inventory
and touch the YubiKey when prompted.

```sh
make -C clusters/backup storage-inventory
```

Match the two 8 TB Seagate enclosures by their [stable links and exact
capacities](../inventory.md#disk-identities). Use the discovered volumes to
identify any existing partitions or signatures before deciding how to
prepare the disks. Check the running extensions for ZFS.

**Result (2026-12-11):** Both assigned Seagate disks matched the inventory
and reported 8,001,563,221,504 bytes each. Both first partitions had a ZFS
signature with label `aa02abdcc641df36`. Talos listed only the schematic
extension status. The [original running schematic](../../clusters/backup/talos/backup-cp1.schematic.yaml)
omits the ZFS extension.

## Identify the existing ZFS pool

Attach only the two Seagate enclosures to a Linux workstation with OpenZFS
and automatic pool import disabled. Scan the two member partitions by
stable ID. This invocation lists matching pools, member layout, and status
without importing a pool.

```zsh
sudo zpool import \
  -d /dev/disk/by-id/usb-Seagate_Expansion_HDD_00000000NAC6HP6W-0:0-part1 \
  -d /dev/disk/by-id/usb-Seagate_Expansion_SW_00000000NAC85XEH-0:0-part1
```

Use this scan when the disposition of the disks is unknown. Keep any disks
that need inspection detached from Backup while testing a ZFS-enabled
installer. [Talos's ZFS extension](https://github.com/siderolabs/extensions)
includes a service that imports available pools at startup.

## Clear the old data disk signatures

The operator confirmed on 2026-12-11 that the existing contents of both
assigned Seagates can be discarded. Keep both enclosures connected to
`backup-cp1` throughout the operation. From the operator workstation on the
Backup LAN, run the manual wipe and then inspect the live inventory. Touch
the YubiKey for the wipe. The inventory also prompts outside a Backup session.

```zsh
make -C clusters/backup storage-wipe &&
  make -C clusters/backup storage-inventory
```

The wipe verifies Backup's UUID, both exact Seagate links, and capacities
before resolving live disk and partition names. It calls Talos's authenticated
`wipe disk --method=FAST` on their partitions first, then on the whole
disks. Talos checks that the targets are unused. The inventory should show
the two assigned disks with no detected signatures or child partitions.
If the wipe is interrupted, check the inventory before retrying.
[Talos v1.14.5 storage API](https://github.com/siderolabs/talos/blob/v1.14.5/internal/app/storaged/server.go)

**Result (2026-12-12):** The authenticated wipe cleared the partition and
whole-disk signatures on both assigned Seagates. The follow-up Talos
inventory showed both 8 TB disks with empty signature fields and no child
partitions.

## Boot the ZFS-enabled image

The [ZFS schematic](../../clusters/backup/talos/backup-cp1-zfs.schematic.yaml)
keeps the early address and Intenso USB storage quirk and adds
`siderolabs/zfs`. Keep Trust's adapter and its OpenBao backend available
during the reboot. From the operator workstation, install the pinned
v1.14.8 client with `make -C clusters/backup tools` and reconcile the
[full Talos configuration](#reconcile-the-running-talos-configuration),
including the ZFS module. Then run the shared upgrade and check Kubernetes health.

```zsh
make -C clusters/backup upgrade TALOS_VERSION=v1.14.8 &&
  make -C clusters/backup cluster-health
```

Touch the YubiKey when prompted. The upgrade verifies the running schematic,
ZFS extension, healthy OS mirror, and encrypted system volumes. Review the
generated `talos/release.json` diff after verification. Commissioning the
encrypted pool follows this checkpoint.

**Result (2026-12-12):** Backup booted v1.14.8 with the ZFS schematic
after the upgrade client reconnected. The upgrade verified the extension,
OS RAID1 mirror, and both encrypted system volumes. All Kubernetes health
checks passed. The verified image is recorded in
[`talos/release.json`](../../clusters/backup/talos/release.json). The install
and validation targets include the ZFS kernel module configuration.

### Recover a boot waiting on the ZFS service

The v1.14.8 [ZFS service](https://github.com/siderolabs/extensions/blob/v1.14.8/storage/zfs/zfs-service.yaml)
waits for `/dev/zfs`. On 2026-12-12, Backup reached
`startAllServices` and waited for `ext-zfs-service` before eventually
completing boot. If the machine configuration lacks the ZFS module
document, [preview the full configuration](#reconcile-the-running-talos-configuration)
and review all differences before applying without a reboot.

```zsh
make -C clusters/backup config-apply &&
  make -C clusters/backup cluster-health
```

Once cluster health passes, check whether the original upgrade recorded
`talos/release.json`. If it exited early, rerun the shared upgrade command
to verify the running image and record it. If the client cannot reach the
Talos API, capture the console and command output before another reboot.

**Result (2026-12-13):** Talos reported that the module patch matched the
running configuration. All seven Backup smoke checks passed, including the
live ZFS kernel module.

## Enroll the Backup ZFS key

The planned `backup-data` mirror uses one raw 32-byte key for its encrypted
root dataset, following Trust's key enrollment workflow. [OpenZFS key format](https://openzfs.github.io/openzfs-docs/man/master/7/zfsprops.7.html#keyformat)

On the operator workstation, prepare the [private wrapped-record checkout](../security/encrypted-record-storage.md)
on its up-to-date `main` branch. Run enrollment from the homelab root.

```zsh
make -C clusters/backup zfs-key-enroll
```

Touch the YubiKey when prompted for wrapping and for independent recovery.
The helper compares the recovered bytes with the generated key in memory
and writes the wrapped record to `secrets/wrapped/backup-data-zfs-r1.json`.
If the record already exists or enrollment was interrupted after writing
it, recover the same record with `make -C clusters/backup zfs-key-verify`.
Commit and push the private record and update the parent pointer before
delivering the key to Backup.

## Install the Backup ZFS key

With `backup-cp1` ready and the wrapped record available at the parent pin,
run this from the operator workstation.

```zsh
make -C clusters/backup tools &&
  make -C clusters/backup zfs-key-install
```

Outside a Backup admin session, touch the YubiKey for the Talos identity.
The helper checks the live hardware UUID even inside a session. Always
authorize recovery of the enrolled ZFS key separately.
The same helper used by Trust runs a temporary receiver pod on
`backup-cp1` with access to `/var/lib/backup-zfs/keys`. Before recovering
the key, it checks that the directory is on encrypted `EPHEMERAL`. The key
travels over authenticated Kubernetes exec stdin. The receiver verifies
`data.key` is root-owned, mode `0600`, and matches the wrapped key. The
helper deletes the temporary namespace when it finishes.
[Kubernetes exec reference](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_exec/)

Expect `PASS: root-only ZFS key verified on encrypted EPHEMERAL.` and
namespace deletion. After an interruption, inspect the temporary
`backup-zfs-key-*` namespace. Repeating the target verifies the existing
file against the wrapped key.

**Result (2026-12-13):** The receiver verified the installed key matched
the wrapped record and was root-owned with mode `0600` on encrypted
`EPHEMERAL`. The helper deleted the temporary namespace.

## Create the encrypted Backup data mirror

Use this manual target once for initial creation, after both assigned
Seagates have been cleared and the ZFS key has been installed. Leave both
enclosures connected throughout. From the operator workstation on the
Backup LAN, run the target and touch the YubiKey for the Talos identity.

```zsh
make -C clusters/backup zfs-pool-create
```

The target verifies Backup's UUID, both exact USB links and capacities,
and the absence of signatures or child partitions. An authenticated Talos
debug container rechecks the live disk mappings and the installed key
before running OpenZFS. It creates one `ashift=12` mirror with an
`aes-256-gcm` encryption root, `mountpoint=none`, and the local raw key.
The target verifies both members are online without errors and the key is
available. [OpenZFS pool creation](https://openzfs.github.io/openzfs-docs/man/8/zpool-create.8.html)

After creation, inspect [ZFS status](#inspect-zfs-storage). If creation
was interrupted, also inspect `storage-inventory` before retrying.
Existing disks after an OS reinstall
need the original pool imported and unlocked with the original wrapped key.
[Verify pool import and key availability after reboot](#verify-the-backup-data-mirror-after-reboot).

**Result (2026-12-13)** The target verified `backup-data` was online on both
Seagates with its encryption key available. All eight Backup smoke checks
passed on the same boot.

## Verify the Backup data mirror after reboot

Keep the [Trust-hosted KMS adapter](trust-talos-kms.md) and its unsealed
OpenBao backend available. Leave both Seagate enclosures connected and keep
the Backup console visible. Run these targets from the operator workstation.
Outside a Backup admin session, each requests a YubiKey touch.

```zsh
make -C clusters/backup reboot &&
  make -C clusters/backup install-status zfs-status
```

The reboot target checks the enrolled node and asks Talos to power-cycle
through firmware and wait for a fresh boot. Check that `install-status`
reports both encrypted system volumes ready. In the ZFS report, confirm
`backup-data` and both mirror members are online and the pool key is
available. If the pool or key check fails, capture the result before
any manual import or unlock. A lost connection can leave the reboot in
progress. Check the console before issuing another reboot request.
[Talos reboot tracking](https://github.com/siderolabs/talos/blob/v1.14.8/cmd/talosctl/cmd/talos/reboot.go)

**Result (2026-12-13)** Talos verified a fresh boot of `backup-cp1`. All
eight smoke checks passed on that boot. The OS RAID1 mirror was healthy,
`STATE` and `EPHEMERAL` were ready with LUKS2, and `backup-data` imported
with its key available automatically.

## Deploy Backup infrastructure

The [Backup infrastructure root](../../clusters/backup/tofu/) installs all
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
Install OpenTofu once with `make -C clusters/backup tofu-tools`.

Backup already has a [wrapped state key](../security/yubikey.md#opentofu-state-keys)
in `secrets/wrapped/backup-opentofu-state-r1.json`. On rebuild, recover the
latest encrypted `backup-infrastructure.tfstate` and its matching key.
If either is missing, stop. To check the key or resume interrupted enrollment
after the record was written, run `make -C clusters/backup tofu-key-verify`.

**First enrollment only.** For a new root with no previous key or state,
run `make -C clusters/backup tofu-key-enroll`. Touch the YubiKey for wrapping
and again for independent recovery. Commit and push the record in the private
submodule, then commit and push the updated parent pin before using the key.

### Plan and apply Backup infrastructure

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-validate tofu-plan
```

Plan and apply each require a YubiKey touch for the state key, even in an
admin shell. On an empty cluster with new state, expect **13 additions**
across five namespaces, seven Helm releases and one StorageClass.

<a name="install-and-verify-backup-zfs-localpv"></a>

| Component | Expected configuration |
| --- | --- |
| [ZFS LocalPV](../../clusters/backup/tofu/zfs-localpv.tf) | `zfs-localpv` in `openebs-zfs`. The `backup-zfs-retain` class uses `backup-data`, `Retain`, `WaitForFirstConsumer` and [allows expansion](https://github.com/hashicorp/terraform-provider-kubernetes/blob/v3.5.0/kubernetes/resource_kubernetes_storage_class_v1.go#L67-L72). |
| [MetalLB](../../clusters/backup/tofu/metallb.tf) | `metallb` in `metallb-system`, then `backup-metallb-config`. The control-plane speaker advertises assigned addresses from `backup-services` on VLAN 10 using Layer 2. Pool `10.10.0.210–10.10.0.219`, automatic allocation off. |
| [Traefik](../../clusters/backup/tofu/traefik.tf) | After the pool, `traefik` in its own namespace requests `10.10.0.210` on TCP 443 only. Its IngressClass is non-default. The controller reads Secrets across all namespaces. |
| [External Secrets Operator](../../clusters/backup/tofu/external-secrets.tf) (ESO) | Controller, webhook and certificate controller in `external-secrets` share a pinned image digest. [Values](../../clusters/backup/helm/values/infrastructure/external-secrets.yaml) enable namespaced `SecretStore` and `ExternalSecret`, disable PushSecrets and cluster-wide variants, and set `rbac.serviceAccountTokenCreate: false`. |
| [cert-manager](../../clusters/backup/tofu/cert-manager.tf) | Local issuance in `cert-manager`. [Values](../../clusters/backup/helm/values/infrastructure/cert-manager.yaml) retain standard CRDs including Order and Challenge, with ACME controllers disabled. Only Trust has ACME issuers and the Cloudflare token. |
| [Metrics Server](../../clusters/backup/tofu/metrics-server.tf) | After cert-manager, the release in `kube-system` uses a self-signed Issuer and Certificate. CA injection enables APIService TLS verification. [`--kubelet-insecure-tls`](../../clusters/backup/helm/values/infrastructure/metrics-server.yaml) applies only to the kubelet connection. |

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
`main` branch. The [publisher](../../scripts/tofu_publish.py) checks the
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
[`backup-zfs-retain` StorageClass](../../clusters/backup/tofu/zfs-localpv.tf)
uses `poolname=backup-data`, `fstype=zfs`, `compression=lz4`,
`WaitForFirstConsumer`, and `Retain`. LocalPV provisioned
a child ZFS filesystem per claim, each inheriting encryption
from `backup-data`. Pool creation and repair remain manual.
[OpenEBS StorageClass parameters](https://openebs.io/docs/user-guides/local-storage-user-guide/local-pv-zfs/configuration/zfs-storageclass-parameters)

The [Backup workload root](../../clusters/backup/tofu-workload/garage.tf)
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
in the configuration. Preserve those blocks and the namespace. If a PVC
is deleted, the StorageClass reclaim policy
retains the PV and its dataset for manual recovery. Record
the claim, PV, CSI volume handle, and backing dataset for each mount. Use
those records to recover and bind the original datasets before starting a
replacement Garage instance. Stop if a previously used claim is missing
or points at a fresh dataset. Starting with empty metadata can initialize
a different Garage node.
[PersistentVolume reclaim policy](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#retain)

Follow the [server checks](#verify-the-garage-server) before relying on
the storage.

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

[Garage and Headlamp share one OpenTofu root](../../clusters/backup/tofu-workload/).
Finish [Backup infrastructure](#deploy-backup-infrastructure) first.
Use the operator workstation on the LAN, from the repository root.
Keep one writer on `../homelab-opentofu-state` on `main`. Resolve pending
recovery or unpublished state before pulling.

On a rebuild, recover `backup-workload.tfstate` and its [wrapped key](../security/yubikey.md#opentofu-state-keys)
`secrets/wrapped/backup-opentofu-workload-state-r1.json`. Check the key
with `make -C clusters/backup tofu-workload-key-verify`. Restore [OpenBao](../../runbooks/trust-openbao-restore.md)
after data loss and [recover the original Garage volumes](#garage-storage-design)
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
[public issuer record](../../clusters/backup/openbao/jwt-issuer.json).
Expect `https://10.10.0.15:6443`. Skip enrollment if the keys match.
For first enrollment, a verified rebuild or [planned rotation](trust-workload-secrets.md#backup-eso-reader-access),
read the current public keys through the authenticated Backup API.

```zsh
make -C clusters/backup eso-issuer-enroll &&
  git diff -- clusters/backup/openbao/jwt-issuer.json
```

The command replaces the local record only. Review the issuer and every
key ID before committing. Investigate unexpected changes. Keep old and
new valid keys overlapping during rotation.

### Review Backup reader access

Exit the Backup shell. Use a [Trust admin shell](02-trust.md#open-an-admin-shell)
with OpenBao unsealed. For first-time workstation setup, run
`make -C clusters/trust tofu-tools && make -C secrets tools`.
Review the [consumer inventory](../../clusters/backup/openbao/consumers.json)
and Trust's [operator policies](trust-workload-secrets.md#inventory-policies).
The preview covers only the Backup readers.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C secrets validate list VERBOSE=1 &&
  make -C clusters/trust openbao-eso-preview tofu-workload-plan
```

| SecretStore and JWT role | Service account | Read access under `workload-kv/backup/` |
| --- | --- | --- |
| `garage-tls` | `garage/garage-tls-reader` | [`garage/tls`](../../secrets/openbao/workload-kv/backup/garage/tls.yaml) |
| `garage-server` | `garage/garage-server-reader` | [`garage/rpc-secret`](../../secrets/openbao/workload-kv/backup/garage/rpc-secret.yaml) and [`garage/admin-token`](../../secrets/openbao/workload-kv/backup/garage/admin-token.yaml) |
| `headlamp-tls` | `headlamp/headlamp-tls-reader` | [`headlamp/tls`](../../secrets/openbao/workload-kv/backup/headlamp/tls.yaml) |

Check the `backup-eso` JWT mount, issuer keys and `backup-eso-<role>`
audiences. Each [namespaced RoleBinding](../../clusters/common/helm/charts/openbao-readers/)
grants the ESO controller permission to request tokens for just that reader.
Token automounting is disabled on all three reader accounts.
The [Trust workload root](../../clusters/trust/tofu-workload/certificate-factory.tf)
owns a namespace and release per publisher, `cert-backup-garage` and
`cert-backup-headlamp`. Expect zero operations and an empty plan on a
current installation. Stop on unrelated changes, replacements or deletions.

### Publish both certificates from Trust

On first setup, after a restore or when grants change, [reconcile access](trust-workload-secrets.md#backup-eso-reader-access)
and require zero operations on repeat preview. Bootstrap also reconciles
the operator and publisher policies. Review these even with an empty reader preview.

```zsh
make -C clusters/trust openbao-secrets-bootstrap &&
  make -C clusters/trust openbao-eso-preview
```

Skip apply and state publication for an empty Trust plan. Otherwise run
`make -C clusters/trust tofu-workload-apply` and confirm the fresh plan.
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
**every** missing path before running [seed](trust-workload-secrets.md#check-and-seed).
It creates eligible entries across the entire inventory. If interrupted,
check again before retrying.

```zsh
make -C secrets seed && make -C secrets check
```

Require all entries `PRESENT`. If the Trust apply changed state, run
`make -C clusters/trust tofu-workload-plan` again. Only after an empty plan,
publish with `make -C clusters/trust tofu-workload-state-publish`.

## Deploy Backup workloads

After [preparing both workloads](#prepare-the-backup-workload-root), exit
the Trust shell and open a [Backup admin shell](#open-an-admin-shell).
Plan and apply each require a YubiKey touch for the workload state key.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-workload-validate tofu-workload-plan
```

For a first deployment with new workload state, expect **eight additions**. Review
both namespaces, their [reader releases](../../clusters/backup/tofu-workload/openbao-readers.tf),
the two [retained claims](#garage-storage-design) and both application releases.

| Release | What to check |
| --- | --- |
| [Garage](../../clusters/backup/tofu-workload/garage.tf) | One [StatefulSet replica](../../clusters/backup/helm/charts/garage/templates/statefulset.yaml) with `--single-node`, both original mounts and the pinned image. Traefik routes S3 only to `garage:3900`. Keep RPC and administration on loopback. |
| [Headlamp](../../clusters/backup/tofu-workload/headlamp.tf) | Pinned image, `backup` context and [viewer bindings](../../clusters/common/helm/values/headlamp-viewer.yaml). [Traefik terminates TLS](../../clusters/backup/helm/values/workloads/headlamp.yaml) and forwards HTTP to `headlamp:80`. |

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
Preserve the Host header and request path through [Traefik](../../clusters/backup/helm/charts/garage/templates/ingress.yaml).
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
Copy a one-hour token for the [shared viewer](../../clusters/common/helm/values/headlamp-viewer.yaml)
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
by the helper. For Trust follow [Trust workload state recovery](trust-openbao.md#publish-encrypted-workload-state).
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

For failed JWT login, check the [issuer and reader grants](trust-workload-secrets.md#backup-eso-reader-access).
ESO refreshes every five minutes. It copies each certificate and key from
the same KV revision. Deleting the ExternalSecret removes its owned Secret.
After authorized rotation of either [Garage server credential](../../clusters/backup/helm/charts/garage/templates/server-secrets.yaml),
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
multipart download. [Real client restores](../backup-and-restore.md#other-backup-coverage)
and recovery after mirror loss remain untested.

### Backup Headlamp results

On 2026-12-19 HTTPS returned 200, the served certificate matched the
synced Secret and viewer login showed `backup-cp1` and both applications.
The operator verified node CPU and memory usage on 2026-12-20.

## Reconcile the running Talos configuration

From the operator workstation, run `make -C clusters/backup config-preview`
and touch the YubiKey for the Backup identity. The target checks that the
committed bundle matches the patches, then generates the full machine
configuration in memory from the bundle, pinned release, and recovered
Talos identity. It checks the authenticated node UUID and MD system disk, compares
all configuration documents, and asks the running node to validate any
changes in no-reboot dry-run mode. It summarizes changed fields without
printing their values. Review the field names against the repository diff
and investigate any unexpected changes before applying.

After reviewing the preview, run `make -C clusters/backup config-apply`.
It runs the same preflight, applies the full desired configuration through
the authenticated no-reboot API, and checks for remaining differences.
Run `make -C clusters/backup smoke-test` to verify cluster health and the
[eight-hour Kubernetes admin certificate policy](../security/security.md#kubernetes-admin-certificates)
on a freshly issued certificate.

Use [the installation targets](#first-encrypted-boot) for a fresh machine
in maintenance mode.

The operator applied the rendered configuration on `backup-cp1`. The
post-apply check confirmed the installer configuration and scheduling
matched the repository. The Talos health check passed, including
Kubernetes readiness and node schedulability.

**Verified on 2026-12-16.** Backup first issued one-hour Kubernetes admin
certificates, then switched to eight hours. Both previews showed only
`cluster.adminKubeconfig.certLifetime`. After each no-reboot apply,
the live configuration matched the repository and all 16 smoke checks
passed. The latest run verified eight hours on a freshly issued certificate.

## Upgrade Talos

Use the [shared Talos upgrade runbook](../../runbooks/talos-upgrade.md).
Backup uses the pinned amd64 Image Factory schematic and Talos's native
upgrade and reboot flow. The maintenance ISO has its own pin. The install
targets use the version and installer in
[`talos/release.json`](../../clusters/backup/talos/release.json). Keep Trust's KMS adapter available during the reboot.
