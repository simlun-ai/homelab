# OpenTofu on Trust and Backup

Each cluster has separate infrastructure and workload state. For a first
install, follow [Trust](../docs/installation/02-trust.md#deploy-trust-infrastructure)
or [Backup](../docs/installation/03-backup.md#deploy-backup-infrastructure).
For a rebuild, start with [Trust recovery](trust-openbao-restore.md) or
[Backup recovery](backup-recovery.md) to protect retained volumes.

## Prepare the state checkout

Run from the repository root on the [prepared workstation](../README.md#workstation-setup)
with approved swap, a YubiKey and verified tmpfs for `RAM_ROOT` (default
`/dev/shm`). Keep Trust and Backup admin shells in separate terminals.

Use a single writer on `main` in the private sibling checkout. Resolve any
[failed apply](#recover-state) or unpublished revision **before pulling or
switching workstations**. Clone only if the checkout is missing.

```zsh
git clone git@github.com:simlun-ai/homelab-opentofu-state.git ../homelab-opentofu-state
```

## Choose the state and key

To check a key or resume enrollment after writing the wrapped record,
run the command for the affected root.

| Cluster | Encrypted state | Verify key | Plan | Verify and publish |
| --- | --- | --- | --- | --- |
| Trust | `trust-infrastructure.tfstate` | `make -C clusters/trust tofu-key-verify` | [Infrastructure](#trust-infrastructure) | [Checks](../docs/installation/02-trust.md#verify-and-publish-infrastructure) |
| Trust | `trust-workload.tfstate` | `make -C clusters/trust tofu-workload-key-verify` | [Workloads](trust-workloads.md#plan-and-apply) | [Checks](trust-workloads.md#verify-and-publish) |
| Backup | `backup-infrastructure.tfstate` | `make -C clusters/backup tofu-key-verify` | [Infrastructure](#backup-infrastructure) | [Checks](../docs/installation/03-backup.md#verify-and-publish-backup-infrastructure) |
| Backup | `backup-workload.tfstate` | `make -C clusters/backup tofu-workload-key-verify` | [Workloads](../docs/installation/03-backup.md#deploy-backup-workloads) | [Checks](../docs/installation/03-backup.md#verify-backup-workloads) |

If an existing root is missing state or a key, [recover it](#lost-state-or-key).
Never enroll a replacement key to open existing state. Each root enforces
AES-GCM for state and plans. The runner keeps the kubeconfig, provider
diagnostics, key socket and recovery files in private tmpfs. Avoid provider
tracing and `tofu state pull`, which prints plaintext.

## Local download cache

From the repository root, `.cache/helm/` holds public chart archives and OCI
manifests shared by all four roots. The runner verifies the pinned SHA-256
digest and size limit on every use. OCI archives also have to match the layer
digest and exact size in the verified manifest. Each release's filename in
the temporary workspace is a symlink to the verified archive. Keep the cache
in place until the command finishes. A warm run makes zero chart requests.

OpenTofu uses `.cache/tofu-providers/<cluster>/` on an executable filesystem.
The first init populates the new path using the committed provider lock file.
Existing downloads under `clusters/<cluster>/bin/tofu-provider-cache/` remain
available. Between runs you can delete either new cache or the entire
repository-root `.cache/`. The next run downloads the required files again.

## Review and publish changes

Use `tofu-plan` for infrastructure or `tofu-workload-plan` for workloads.
Expect zero changes on a current installation. Stop on unexpected changes,
replacements or deletions. Skip apply and publication for an empty plan.
For intended changes, review the fresh plan at the apply prompt.

During [OpenBao recovery](trust-openbao-restore.md#restore-service-and-scheduled-jobs),
follow the restore procedure's publication order. For routine changes, run
the checks for the affected root, repeat the plan and require zero changes.
Publish changed state only, using `tofu-state-publish` for infrastructure
or `tofu-workload-state-publish` for workloads.

The [publisher](../scripts/tofu_publish.py) verifies the private origin,
current `main` tip, encrypted envelope and key ID. For existing state it
requires matching lineage and an increased serial. It commits and pushes
only this root's state. Use `MESSAGE='Update Trust infrastructure state after rebuild'`
to override the default message. If the push fails, inspect the local
commit and remote history before retrying the push.

## Trust infrastructure

Use a [Trust admin shell](trust.md#open-an-admin-shell). The infrastructure
root passes the Cloudflare Secret name to the issuers. A separate
[helper](trust-cert-manager.md#deliver-the-dns-token) supplies its value.
Protect older encrypted state revisions that contain the original token.
Use the [rotation procedure](trust-cert-manager.md#rotate-the-dns-token)
to update the token independently of OpenTofu.

Confirm `trust-cp1` is schedulable and the [data mirror](trust.md#verify-trust-data-storage-after-a-reboot)
is healthy. Run the [infrastructure plan](../docs/installation/02-trust.md#plan-and-apply-infrastructure)
with the existing key and state. Review the resources below before applying.

| Component | Expected configuration |
| --- | --- |
| [ZFS LocalPV](../clusters/trust/tofu/zfs-localpv.tf) | `zfs-localpv` in `openebs-zfs`, then the non-default `trust-zfs-rehearsal` and `trust-zfs-retain` classes on the existing `trust-data` pool. |
| [cert-manager](../clusters/trust/tofu/cert-manager.tf) | `cert-manager`, then `trust-acme-issuers` for staging and production. Both issuers reference `trust-cert-manager-cloudflare`. |
| [MetalLB](../clusters/trust/tofu/metallb.tf) | `metallb` in `metallb-system`, then `trust-metallb-config` for the VLAN 10 pool and Layer 2 advertisement. |
| [Metrics Server](../clusters/trust/tofu/metrics-server.tf) | `metrics-server` in `kube-system` after cert-manager. [TLS settings](../clusters/trust/helm/values/infrastructure/metrics-server.yaml) enable APIService verification and disable verification only on the kubelet connection. |

Follow the [infrastructure checks and state publication](../docs/installation/02-trust.md#verify-and-publish-infrastructure).
For a rebuild, return to [retained Zot registration](trust-openbao-restore.md#restore-infrastructure-and-register-zot)
before proceeding with workloads.

### Verify the Trust storage policies

Use disposable claims only. Check `kubectl get csinode trust-cp1 -o yaml`
for `zfs.csi.openebs.io`. For each class, create a scratch PVC in a temporary
namespace and mount it in a test pod. Both use `WaitForFirstConsumer`.

1. Record the bound PV, CSI handle and corresponding dataset. Write a
   non-secret fixture, replace the pod and verify the bytes on the same PVC.
2. Use [Talos debug](trust.md#inspect-trust-zfs-properties-with-talos-debug)
   to check `encryption=aes-256-gcm`, `encryptionroot=trust-data` and effective
   compression. Expect `lz4` for `trust-zfs-retain`.
3. Delete the test pod and scratch PVC. For `trust-zfs-rehearsal` (`Delete`),
   verify the PV and dataset disappear. For `trust-zfs-retain` (`Retain`),
   expect a `Released` PV and intact dataset. Match the scratch PV, handle
   and dataset before deliberately reclaiming **only that test volume**.
   Verify both PV and dataset are gone, then delete the test namespace.

Retention still depends on the Pi and mirror. Keep independent
[OpenBao snapshots](../docs/backup-and-restore.md#openbao-online-backups).

## Backup infrastructure

In a [Backup admin shell](backup.md#open-an-admin-shell), review the
[infrastructure plan](../docs/installation/03-backup.md#plan-and-apply-backup-infrastructure)
against the existing `backup-data` mirror. Backup installs ESO here.
Trust installs it with workloads.

| Component | Expected configuration |
| --- | --- |
| [ZFS LocalPV](../clusters/backup/tofu/zfs-localpv.tf) | `zfs-localpv` in `openebs-zfs`. The `backup-zfs-retain` class uses `backup-data`, `Retain`, `WaitForFirstConsumer` and [allows expansion](https://github.com/hashicorp/terraform-provider-kubernetes/blob/v3.5.0/kubernetes/resource_kubernetes_storage_class_v1.go#L67-L72). |
| [MetalLB](../clusters/backup/tofu/metallb.tf) | `metallb` in `metallb-system`, then `backup-metallb-config`. The control-plane speaker advertises assigned addresses from `backup-services` on VLAN 10 using Layer 2. Pool `10.10.0.210–10.10.0.219`, automatic allocation off. |
| [Traefik](../clusters/backup/tofu/traefik.tf) | After the pool, `traefik` in its own namespace requests `10.10.0.210` on TCP 443 only. Its IngressClass is non-default. The controller reads Secrets across all namespaces. |
| [External Secrets Operator](../clusters/backup/tofu/external-secrets.tf) (ESO) | Controller, webhook and certificate controller in `external-secrets` share a pinned image digest. [Values](../clusters/backup/helm/values/infrastructure/external-secrets.yaml) enable namespaced `SecretStore` and `ExternalSecret`, disable PushSecrets and cluster-wide variants, and set `rbac.serviceAccountTokenCreate: false`. |
| [cert-manager](../clusters/backup/tofu/cert-manager.tf) | Local issuance in `cert-manager`. [Values](../clusters/backup/helm/values/infrastructure/cert-manager.yaml) retain standard CRDs including Order and Challenge, with ACME controllers disabled. Only Trust has ACME issuers and the Cloudflare token. |
| [Metrics Server](../clusters/backup/tofu/metrics-server.tf) | After cert-manager, the release in `kube-system` uses a self-signed Issuer and Certificate. CA injection enables APIService TLS verification. [`--kubelet-insecure-tls`](../clusters/backup/helm/values/infrastructure/metrics-server.yaml) applies only to the kubelet connection. |

Follow the [Backup checks and state publication](../docs/installation/03-backup.md#verify-and-publish-backup-infrastructure).
For webhook, certificate or metrics failures, [inspect the deployment](backup.md#recover-from-a-failed-infrastructure-deployment).

## Recover state

Inspect the local encrypted state after a failed apply. If OpenTofu
retained `errored.tfstate`, **keep the workstation running**. Recover
before another plan, apply or pull. Recovery needs only the wrapped state
key. The helper checks file ownership, permissions and tmpfs, then uses
OpenTofu's lineage and serial checks.

Run **only the command for the failed root**, substituting the exact RAM
path printed by the helper. Keep the RAM copy until the next plan verifies
the encrypted state and accounts for any resources created before failure.

### Trust infrastructure state

```zsh
make -C clusters/trust tofu-state-recover \
  TOFU_RECOVERY_FILE=/dev/shm/trust-tofu-recovery-REPLACE/errored.tfstate
```

### Trust workload state

```zsh
make -C clusters/trust tofu-workload-state-recover \
  TOFU_RECOVERY_FILE=/dev/shm/trust-tofu-workload-recovery-REPLACE/errored.tfstate
```

### Backup infrastructure state

```zsh
make -C clusters/backup tofu-state-recover \
  TOFU_RECOVERY_FILE=/dev/shm/backup-tofu-recovery-REPLACE/errored.tfstate
```

### Backup workload state

```zsh
make -C clusters/backup tofu-workload-state-recover \
  TOFU_RECOVERY_FILE=/dev/shm/backup-tofu-workload-recovery-REPLACE/errored.tfstate
```

### Lost state or key

Restore the latest committed ciphertext and matching
[wrapped key generation](../secrets/yubikey.md#opentofu-state-keys).
Keep older generations for backups. [Verify the key](#choose-the-state-and-key)
and reconcile the plan with the live cluster before applying. Preserve
the original pools and their separate keys on [Trust](trust-recovery.md#recover-trust-data-on-the-workstation)
and [Backup](backup-recovery.md). Restoring OpenTofu state
cannot restore [OpenBao data](trust-openbao-restore.md) or [Garage volumes](backup-recovery.md#original-garage-bindings).
