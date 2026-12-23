# Maintain Trust workloads

The [Trust workload root](../clusters/trust/tofu-workload/) deploys all
releases in one apply. Choose the path before changing anything.

| Situation | Start here |
| --- | --- |
| Running Trust | After a restart, [unseal with the original share](trust-openbao-initialize.md#unseal-and-verify). For configuration changes, review the plan below. |
| Rebuild, missing data or unexpectedly uninitialized OpenBao | Follow [production recovery](trust-openbao-restore.md) from the start. Preserve the Raft dataset and register the retained Zot volume **before** the workload apply. The restore helper owns initialization and import. Skip seeding. |
| First deployment | [Install the workload root](../docs/installation/02-trust.md#deploy-trust-workloads). |

## Plan and apply

In a [Trust admin shell](trust.md#open-an-admin-shell), confirm
[Trust infrastructure](opentofu.md#trust-infrastructure) is ready.
Resolve [pending recovery](opentofu.md#recover-state) or unpublished
state before pulling the [private checkout](opentofu.md#prepare-the-state-checkout).

Use the [workload plan and apply commands](../docs/installation/02-trust.md#plan-and-apply-workloads)
with the original state and key. Check these releases and addresses
under `.k8s-aux.simlun.se` before confirming.

| Release | What to check | DNS and IP |
| --- | --- | --- |
| [`openbao`](../clusters/trust/helm/values/workloads/openbao.yaml) | One Raft replica on a retained 10 GiB `trust-zfs-retain` claim. Production TLS, manual unseal. | `bao` → `10.10.0.200` |
| [`openbao-restore` and `openbao-jobs`](../clusters/trust/tofu-workload/openbao-jobs.tf) | Separate 10 GiB `trust-zfs-rehearsal` claim. Both backup and isolated restore schedules enabled. | Rehearsal API on loopback |
| [`external-secrets`](../clusters/trust/tofu-workload/external-secrets.tf) | External Secrets Operator (ESO) precedes Zot and the certificate publishers. | Internal |
| [`zot`](../clusters/trust/tofu-workload/zot.tf) | Retained 20 GiB claim. Waits for TLS and the ESO publisher verifier. | `registry` → `10.10.0.201` |
| [`talos-backup`](../clusters/trust/tofu-workload/talos-kms.tf) | One adapter per registered cluster with nodes. Helm creates `talos-kms`. | `kms-backup` → `10.10.0.202` |
| [`headlamp`](../clusters/trust/tofu-workload/headlamp.tf) | Trust viewer, production TLS. | `headlamp-trust` → `10.10.0.203` |
| [`cert-backup-garage` and `cert-backup-headlamp`](../clusters/trust/tofu-workload/certificate-factory.tf) | One namespace and release per certificate publisher. | Backup serves both certificates through Traefik |

### Apply the reviewed changes

Follow the [OpenTofu review and publication rules](opentofu.md#review-and-publish-changes).

**During production recovery**, return immediately to [suspend the jobs and
verify the claims](trust-openbao-restore.md#hold-the-schedules).
The recovery procedure controls import, unseal, traffic and schedules.

For an existing instance, [replace the OpenBao pod, unseal and verify HTTPS](trust-openbao-network.md#wait-for-the-replacement-and-unseal)
only when its `OnDelete` template needs to roll out. Reconcile
[changed secret grants](workload-secrets.md#deploy-and-bootstrap)
and [KMS registrations](talos-kms-adapter.md#configure-openbao-and-deploy)
as needed, then [verify](#verify-and-publish).

## Verify and publish

Allow DNS-01 issuance and ESO sync to finish. The [workload suite](trust.md#smoke-test-the-running-installation)
requires a successful [scheduled backup and isolated restore](trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore).
On first setup, check both receipts after the schedules run. Manual Jobs
cannot satisfy these checks.

```zsh
make -C secrets check &&
  make -C clusters/trust smoke-test-workload
```

Every inventory entry must be `PRESENT` and all workload checks must pass. The KMS probe
checks TLS. Verify [actual Backup unlock](backup-recovery.md#verify-backup-kms-after-trust-recovery)
separately after recovery.

### Publish encrypted workload state

Only if state changed, run `make -C clusters/trust tofu-workload-plan`
again and require zero changes. Use the [shared publisher](opentofu.md#review-and-publish-changes)
once for `trust-workload.tfstate`.

```zsh
make -C clusters/trust tofu-workload-state-publish
```
