# Deploy Trust infrastructure with OpenTofu

One [infrastructure root](../clusters/trust/tofu/) installs ZFS LocalPV,
cert-manager, MetalLB and Metrics Server. Verify it before deploying
[workloads](../docs/installation/trust-openbao.md) in their separate state.
For a rebuild, follow the [OpenBao restore order](trust-openbao-restore.md)
to protect retained volumes.

## 1. Prepare tools and the state checkout

Run from the homelab root on the designated Linux operator workstation
with approved swap, a YubiKey and verified tmpfs for `RAM_ROOT` (default
`/dev/shm`). Set up the tools once.

```zsh
git submodule update --init -- tools/homelab-hsm secrets/wrapped &&
  make python-tools &&
  make -C clusters/trust tools tofu-tools
```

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

**First enrollment only.** For a new root with no previous key or state,
run `make -C clusters/trust tofu-key-enroll`. Touch once to wrap the 32-byte
key and again for independent recovery. Push the record to the private
submodule, then [update and push the parent pin](../docs/security/encrypted-record-storage.md#checkout-and-updates).

Plan and apply also need `secrets/wrapped/trust-cert-manager-cloudflare.json`.
Reuse the existing record or [prepare the dedicated DNS token](../docs/installation/trust-cert-manager.md#prepare-the-wrapped-token)
before the first plan.

## 3. Validate, plan, and install

Open a [Trust admin shell](../docs/installation/02-trust.md#open-an-admin-shell)
with `make -C clusters/trust admin-session`. Defer the full smoke suite until
workloads are ready. Confirm `trust-cp1` is Ready and schedulable and
[`trust-data`](../docs/installation/02-trust.md#verify-trust-data-storage-after-a-reboot)
is online and unlocked. If the control-plane `NoSchedule` taint remains,
[reconcile Talos](../docs/installation/02-trust.md#reconcile-the-running-talos-configuration)
first. Check the preview for unrelated changes.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/trust tofu-validate tofu-plan
```

Validation checks pinned charts and locked providers without contacting
the cluster. Each plan and apply needs separate YubiKey touches for the state
key and DNS token. Outside an admin session, the Talos identity also needs
a touch. Keep your finger off during each no-touch check, tap when prompted
and lift after confirmation.

On an empty cluster with new state, expect **12 additions** across three
namespaces, six Helm releases, two StorageClasses and one Secret.

| Component | Expected configuration |
| --- | --- |
| [ZFS LocalPV](../clusters/trust/tofu/zfs-localpv.tf) | `zfs-localpv` in `openebs-zfs`, then the non-default `trust-zfs-rehearsal` and `trust-zfs-retain` classes on the existing `trust-data` pool. |
| [cert-manager](../clusters/trust/tofu/cert-manager.tf) | `cert-manager` and the `trust-cert-manager-cloudflare` Secret in `cert-manager`, then `trust-acme-issuers` for staging and production. |
| [MetalLB](../clusters/trust/tofu/metallb.tf) | `metallb` in `metallb-system`, then `trust-metallb-config` for the VLAN 10 pool and Layer 2 advertisement. |
| [Metrics Server](../clusters/trust/tofu/metrics-server.tf) | `metrics-server` in `kube-system` after cert-manager. [TLS settings](../clusters/trust/helm/values/infrastructure/metrics-server.yaml) enable APIService verification and disable verification only on the kubelet connection. |

Expect zero changes on an unchanged installation. Stop on unexpected
changes, replacements or deletions. For an empty plan, skip apply and
publication. Otherwise review the fresh plan at the prompt before confirming.

```zsh
make -C clusters/trust tofu-apply
```

<a name="4-verify-and-recover"></a>

## 4. Verify and publish

Allow time for issuer registration and the first metrics sample. In the
Trust admin shell, expect [14/14 checks](../docs/installation/02-trust.md#smoke-test-the-running-installation),
including both issuers, MetalLB controller and speaker readiness, and node
metrics. The coordinator KMS window can stay locked.

```zsh
make -C clusters/trust smoke-test-infrastructure &&
  kubectl -n metallb-system get ipaddresspool/trust-services l2advertisement/trust-services -o yaml
```

Confirm `10.10.0.200-10.10.0.209`, `autoAssign: false` and an advertisement
for `trust-services`. On first install or after relevant changes, verify
[staging DNS-01 issuance](../docs/installation/trust-cert-manager.md#verify-staging-dns-01)
and [both storage policies](#5-verify-the-storage-policies) separately.

If apply or verification fails, [inspect state](#recover-state) before
retrying. After successful verification **with changed state**, run
`make -C clusters/trust tofu-plan` again and require zero changes. Publish
the encrypted infrastructure state once.

```zsh
make -C clusters/trust tofu-state-publish
```

The [publisher](../scripts/tofu_publish.py) verifies the private origin,
current `main` tip, encrypted envelope and key ID. For existing state it
requires matching lineage and an increased serial. It commits and pushes
only this root's state. Use `MESSAGE='Update Trust infrastructure state after rebuild'`
to override the default message. If the push fails, inspect the local
commit and remote history before retrying the push.

**Verified 2026-12-20.** All 14 infrastructure checks passed and the plan
was empty. The initial rollout was incremental. A fresh install with new
state in one apply remains untested.

<a name="5-verify-the-production-retention-policy"></a>

## 5. Verify the storage policies

Use disposable claims only. Check `kubectl get csinode trust-cp1 -o yaml`
for `zfs.csi.openebs.io`. For each class, create a scratch PVC in a temporary
namespace and mount it in a test pod. Both use `WaitForFirstConsumer`.

1. Record the bound PV, CSI handle and corresponding dataset. Write a
   non-secret fixture, replace the pod and verify the bytes on the same PVC.
2. Use [Talos debug](../docs/installation/02-trust.md#inspect-trust-zfs-properties-with-talos-debug)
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
[wrapped key generation](../docs/security/yubikey.md#opentofu-state-keys).
Run `make -C clusters/trust tofu-key-verify tofu-plan` and reconcile the
plan with the live cluster before applying. Preserve `trust-data` and its
[separate ZFS key](../docs/installation/02-trust.md#recover-trust-data-on-the-workstation).
Keep older key generations for backups.

The runner keeps the kubeconfig, provider diagnostics, key socket and
recovery files in private tmpfs. The root enforces AES-GCM for state and
plans. Avoid provider tracing and `tofu state pull`, which prints plaintext.
