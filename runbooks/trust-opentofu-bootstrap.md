# Maintain Trust infrastructure with OpenTofu

One [infrastructure root](../clusters/trust/tofu/) installs ZFS LocalPV,
cert-manager, MetalLB and Metrics Server. Verify it before deploying
[workloads](trust-openbao.md) in their separate state.
For a rebuild, follow the [OpenBao restore order](trust-openbao-restore.md)
to protect retained volumes.

For a new cluster, [install the infrastructure](../docs/installation/02-trust.md#deploy-trust-infrastructure)
after preparing the state checkout below.

## 1. Prepare tools and the state checkout

Run from the homelab root on the [prepared workstation](../docs/installation/02-trust.md#prepare-the-operator-workstation)
with approved swap, a YubiKey and verified tmpfs for `RAM_ROOT` (default
`/dev/shm`).

Use a single writer on `main` in the private sibling checkout. Resolve any
[failed apply](#recover-state) or unpublished revision **before pulling or
switching workstations**. Clone only if the checkout is missing.

```zsh
git clone git@github.com:simlun-ai/homelab-opentofu-state.git ../homelab-opentofu-state
```

<a name="2-enroll-the-state-key"></a>

## 2. Prepare the state key and Cloudflare token

Trust already has `trust-infrastructure.tfstate` in the private checkout.
Reuse `secrets/wrapped/trust-opentofu-state-r1.json`. If either is missing,
[recover state](#recover-state). To check the key or resume an interrupted
enrollment after the record was written, run `make -C clusters/trust tofu-key-verify`.

[Prepare the DNS token](trust-cert-manager.md#prepare-the-wrapped-token)
if needed. Plan and apply both recover it.

<a name="3-validate-plan-and-install"></a>

## 3. Plan and install

Use the [Trust admin shell](trust.md#open-an-admin-shell). The infrastructure
suite runs independently of the workload releases.

Confirm `trust-cp1` is schedulable and the [data mirror](trust.md#verify-trust-data-storage-after-a-reboot)
is healthy. Run the [infrastructure plan](../docs/installation/02-trust.md#plan-and-apply-infrastructure)
with the existing key and state. Review the resources below before applying.

| Component | Expected configuration |
| --- | --- |
| [ZFS LocalPV](../clusters/trust/tofu/zfs-localpv.tf) | `zfs-localpv` in `openebs-zfs`, then the non-default `trust-zfs-rehearsal` and `trust-zfs-retain` classes on the existing `trust-data` pool. |
| [cert-manager](../clusters/trust/tofu/cert-manager.tf) | `cert-manager` and the `trust-cert-manager-cloudflare` Secret in `cert-manager`, then `trust-acme-issuers` for staging and production. |
| [MetalLB](../clusters/trust/tofu/metallb.tf) | `metallb` in `metallb-system`, then `trust-metallb-config` for the VLAN 10 pool and Layer 2 advertisement. |
| [Metrics Server](../clusters/trust/tofu/metrics-server.tf) | `metrics-server` in `kube-system` after cert-manager. [TLS settings](../clusters/trust/helm/values/infrastructure/metrics-server.yaml) enable APIService verification and disable verification only on the kubelet connection. |

Expect zero changes on an unchanged installation. Stop on unexpected
changes, replacements or deletions. For an empty plan, skip apply and
publication. Otherwise review the fresh plan at the prompt before confirming.

<a name="4-verify-and-recover"></a>

## 4. Verify and publish

Follow the [infrastructure checks and state publication](../docs/installation/02-trust.md#verify-and-publish-infrastructure).
For a rebuild, return to [retained Zot registration](trust-openbao-restore.md#restore-infrastructure-and-register-zot)
before proceeding with workloads.

The [publisher](../scripts/tofu_publish.py) verifies the private origin,
current `main` tip, encrypted envelope and key ID. For existing state it
requires matching lineage and an increased serial. It commits and pushes
only this root's state. Use `MESSAGE='Update Trust infrastructure state after rebuild'`
to override the default message. If the push fails, inspect the local
commit and remote history before retrying the push.

<a name="5-verify-the-production-retention-policy"></a>

## 5. Verify the storage policies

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

## Recover state

Inspect the private checkout for partial changes. If the helper reports
`errored.tfstate`, keep the workstation running. Recover **before another
plan, apply or pull** using the exact RAM path printed by the helper.

```zsh
make -C clusters/trust tofu-state-recover \
  TOFU_RECOVERY_FILE=/dev/shm/trust-tofu-recovery-REPLACE/errored.tfstate
```

Recovery needs only the wrapped state key. The helper checks file ownership,
permissions and tmpfs, then uses OpenTofu's lineage and serial checks.
Keep the RAM copy until the next plan verifies the encrypted state and
accounts for any resources created before failure.

For lost state, restore the latest committed ciphertext and matching
[wrapped key generation](../secrets/yubikey.md#opentofu-state-keys).
Run `make -C clusters/trust tofu-key-verify tofu-plan` and reconcile the
plan with the live cluster before applying. Preserve `trust-data` and its
[separate ZFS key](trust-recovery.md#recover-trust-data-on-the-workstation).
Keep older key generations for backups.

The runner keeps the kubeconfig, provider diagnostics, key socket and
recovery files in private tmpfs. The root enforces AES-GCM for state and
plans. Avoid provider tracing and `tofu state pull`, which prints plaintext.
