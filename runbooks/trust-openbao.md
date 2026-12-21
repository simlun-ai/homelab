# Maintain Trust workloads

The [Trust workload root](../clusters/trust/tofu-workload/) deploys all
releases in one apply. Choose the path before changing anything.

| Situation | Start here |
| --- | --- |
| Running Trust | After a restart, [unseal with the original share](trust-openbao-initialize.md#unseal-and-verify). For configuration changes, review the plan below. |
| Rebuild, missing data or unexpectedly uninitialized OpenBao | Follow [production recovery](trust-openbao-restore.md) from the start. Preserve the Raft dataset and register the retained Zot volume **before** the workload apply. The restore helper owns initialization and import. Skip seeding. |
| First deployment | [Install the workload root](../docs/installation/02-trust.md#deploy-trust-workloads). |

## Prepare the operator workstation

Finish [Trust infrastructure](trust-opentofu-bootstrap.md)
first. Reuse the private state checkout on `main` and the
[Trust admin shell](trust.md#open-an-admin-shell). Keep the YubiKey ready.
Resolve [pending recovery](#recover-workload-state) or unpublished state
before pulling.

<a name="enroll-the-workload-state-key"></a>

## Check the workload state key

Trust already uses `trust-workload.tfstate` and
`secrets/wrapped/trust-opentofu-workload-state-r1.json`. If either is
missing, [recover it](#recover-workload-state). To verify the key or resume
after the record was written, run `make -C clusters/trust tofu-workload-key-verify`.

## Plan and apply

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
| [`cert-backup-garage` and `cert-backup-headlamp`](../clusters/trust/tofu-workload/certificate-factory.tf) | One namespace and release per certificate publisher. | Backup serves both endpoints |

### Apply the reviewed changes

Expect zero changes on a current installation. Stop on unrelated changes,
replacements or deletions. With an empty plan, skip apply and publication.
Otherwise review the fresh plan at the prompt before confirming.

**During production recovery**, return immediately to [suspend the jobs and
verify the claims](trust-openbao-restore.md#hold-the-schedules).
The recovery procedure controls import, unseal, traffic and schedules.

For an existing instance, [replace the OpenBao pod, unseal and verify HTTPS](trust-openbao-network.md#wait-for-the-replacement-and-unseal)
only when its `OnDelete` template needs to roll out. Reconcile
[changed secret grants](trust-workload-secrets.md#deploy-and-bootstrap)
and [KMS registrations](trust-talos-kms.md#configure-openbao-and-deploy)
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

Expect every inventory entry `PRESENT` and 11/11 checks. The KMS probe
checks TLS. Verify [actual Backup unlock](backup-recovery.md#verify-backup-kms-after-trust-recovery)
separately after recovery.

### Publish encrypted workload state

Only if state changed, run `make -C clusters/trust tofu-workload-plan`
again and require zero changes. Use the [shared publisher](trust-opentofu-bootstrap.md#4-verify-and-publish)
once for `trust-workload.tfstate`.

```zsh
make -C clusters/trust tofu-workload-state-publish
```

## Recover workload state

After a failed apply, inspect local state before retrying. If the helper
reports `errored.tfstate`, keep the workstation running. Recover **before
another plan, apply or pull** with the exact RAM path printed.

```zsh
make -C clusters/trust tofu-workload-state-recover \
  TOFU_RECOVERY_FILE=/dev/shm/trust-tofu-workload-recovery-REPLACE/errored.tfstate
```

Keep the RAM copy until the next plan accounts for partial changes. For
lost state, restore the latest committed ciphertext and matching wrapped
key generation, then verify the key and review the plan against the live
cluster. [OpenBao data recovery](trust-openbao-restore.md)
uses its own snapshots and original share.
