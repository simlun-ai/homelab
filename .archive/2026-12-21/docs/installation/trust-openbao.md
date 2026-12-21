# Deploy Trust workloads

The [Trust workload root](../../../../clusters/trust/tofu-workload/) deploys all
releases in one apply. Choose the path before changing anything.

| Situation | Start here |
| --- | --- |
| Running Trust | After a restart, [unseal with the original share](../../../../runbooks/trust-openbao-initialize.md#unseal-and-verify). For configuration changes, review the plan below. |
| Rebuild, missing data or unexpectedly uninitialized OpenBao | Follow [production recovery](../../../../runbooks/trust-openbao-restore.md) from the start. Preserve the Raft dataset and register the retained Zot volume **before** the workload apply. The restore helper owns initialization and import. Skip seeding. |
| First deployment with no existing data or credentials | Prepare the state key, DNS and access below. After applying, follow [first setup](#first-setup). |

## Prepare the operator workstation

Finish [Trust infrastructure](../../runbooks/trust-opentofu-bootstrap.md)
first. Reuse the private state checkout on `main` and the
[Trust admin shell](02-trust.md#open-an-admin-shell). Keep the YubiKey ready.
Resolve [pending recovery](#recover-workload-state) or unpublished state
before pulling.

For first setup, confirm the addresses are free on VLAN 10. Add the UniFi
A records below and restrict TCP 443 to the intended clients. Check
[OpenBao client access](../../../../docs/network.md#openbao-client-access). Keep the
registry off the WAN. The [OpenBao listener](../../../../runbooks/trust-openbao-network.md)
binds all pod IPv4 interfaces before the Service has a ready endpoint.
Restrict access to the uninitialized API, including the pod IP, before
deployment. OpenBao and ESO must be able to start independently of Zot.
Check the [pinned KMS image and registrations](../../../../runbooks/trust-talos-kms.md#prepare-the-image-and-backup-registration).

## Enroll the workload state key

Trust already uses `trust-workload.tfstate` and
`secrets/wrapped/trust-opentofu-workload-state-r1.json`. If either is
missing, [recover it](#recover-workload-state). To verify the key or resume
after the record was written, run `make -C clusters/trust tofu-workload-key-verify`.

**New root only.** With no prior state or key, use a clean private `main`
checkout. Touch once to wrap and again to verify independent recovery.

```zsh
git -C secrets/wrapped switch main &&
  git -C secrets/wrapped pull --ff-only &&
  make -C clusters/trust tofu-workload-key-enroll
```

[Push only the wrapped record and pin the private revision](../../../../docs/security/encrypted-record-storage.md#checkout-and-updates)
before relying on it.

## Plan and apply

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C secrets validate &&
  make -C clusters/trust tofu-workload-plan
```

Plan and apply each need a YubiKey touch for the workload key. Outside a
Trust session the Talos identity also needs a touch. With infrastructure
ready and no previous workloads or state, expect **16 additions** across
seven namespaces and nine Helm releases. The DNS suffix is `.k8s-aux.simlun.se`.

| Release | What to check | DNS and IP |
| --- | --- | --- |
| [`openbao`](../../../../clusters/trust/helm/values/workloads/openbao.yaml) | One Raft replica on a retained 10 GiB `trust-zfs-retain` claim. Production TLS, manual unseal. | `bao` → `10.10.0.200` |
| [`openbao-restore` and `openbao-jobs`](../../../../clusters/trust/tofu-workload/openbao-jobs.tf) | Separate 10 GiB `trust-zfs-rehearsal` claim. Both backup and isolated restore schedules enabled. | Rehearsal API on loopback |
| [`external-secrets`](../../../../clusters/trust/tofu-workload/external-secrets.tf) | External Secrets Operator (ESO) precedes Zot and the certificate publishers. | Internal |
| [`zot`](../../../../clusters/trust/tofu-workload/zot.tf) | Retained 20 GiB claim. Waits for TLS and the ESO publisher verifier. | `registry` → `10.10.0.201` |
| [`talos-backup`](../../../../clusters/trust/tofu-workload/talos-kms.tf) | One adapter per registered cluster with nodes. Helm creates `talos-kms`. | `kms-backup` → `10.10.0.202` |
| [`headlamp`](../../../../clusters/trust/tofu-workload/headlamp.tf) | Trust viewer, production TLS. | `headlamp-trust` → `10.10.0.203` |
| [`cert-backup-garage` and `cert-backup-headlamp`](../../../../clusters/trust/tofu-workload/certificate-factory.tf) | One namespace and release per certificate publisher. | Backup serves both endpoints |

### Apply the reviewed changes

Expect zero changes on a current installation. Stop on unrelated changes,
replacements or deletions. With an empty plan, skip apply and publication.
Otherwise review the fresh plan at the prompt before confirming.

```zsh
make -C clusters/trust tofu-workload-apply
```

**During production recovery**, return immediately to [suspend the jobs and
verify the claims](../../../../runbooks/trust-openbao-restore.md#hold-the-schedules).
The recovery procedure controls import, unseal, traffic and schedules.

For an existing instance, [replace the OpenBao pod, unseal and verify HTTPS](../../../../runbooks/trust-openbao-network.md#wait-for-the-replacement-and-unseal)
only when its `OnDelete` template needs to roll out. Reconcile
[changed secret grants](../../../../runbooks/trust-workload-secrets.md#deploy-and-bootstrap)
and [KMS registrations](../../../../runbooks/trust-talos-kms.md#configure-openbao-and-deploy)
as needed, then [verify](#verify-and-publish).

## First setup

Only for a genuinely new installation. Helm can return while OpenBao is
sealed and dependent services are waiting. Both CronJobs are enabled.

```zsh
kubectl -n openbao wait --for=condition=Ready certificate/openbao-api --timeout=10m &&
  kubectl -n openbao wait --for=jsonpath='{.status.phase}'=Bound pvc/data-openbao-0 --timeout=2m &&
  kubectl -n openbao wait --for=jsonpath='{.status.containerStatuses[0].state.running.startedAt}' pod/openbao-0 --timeout=2m &&
  kubectl -n openbao get pod/openbao-0 pvc/data-openbao-0 service/openbao-https -o wide
```

1. Confirm the new retained claim, `trust-cp1` and `10.10.0.200`.
   [Check initialization status, initialize once, publish both
   wrapped records and unseal](../../../../runbooks/trust-openbao-initialize.md). Verify
   [production HTTPS](../../../../runbooks/trust-openbao-network.md#verify-https-and-publish-state).
2. [Configure R2 and snapshot access](../../../../runbooks/trust-openbao-backup-operations.md#configure-the-backup-repository).
   Initialize only a new repository. Verify the schedules below.
3. [Bootstrap KV and ESO](../../../../runbooks/trust-workload-secrets.md#deploy-and-bootstrap).
   Review all missing entries before [seeding](../../../../runbooks/trust-workload-secrets.md#check-and-seed).
   Check [Zot delivery](trust-zot.md#enroll-the-publisher) and the
   [certificate publishers](trust-cert-manager.md#publish-the-garage-certificate).
4. Confirm Zot serves the pinned adapter digest. For an empty registry,
   [publish the image](trust-zot.md#publish-the-first-image). If the digest
   differs, review the changed pin and plan separately. Configure
   [Transit access and recovery checks](../../../../runbooks/trust-talos-kms.md#configure-openbao-and-deploy)
   before relying on Backup unlock. If Backup already uses encrypted
   disks, recover its original Transit key. Never create a replacement.
5. Verify [Headlamp login](trust-headlamp.md#deploy-and-verify).

## Verify and publish

Allow DNS-01 issuance and ESO sync to finish. The [workload suite](02-trust.md#smoke-test-the-running-installation)
requires a successful [scheduled backup and isolated restore](../../../../runbooks/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore).
On first setup, check both receipts after the schedules run. Manual Jobs
cannot satisfy these checks.

```zsh
make -C secrets check &&
  make -C clusters/trust smoke-test-workload
```

Expect all seven inventory entries `PRESENT` and 11/11 checks. The KMS probe
checks TLS. Verify [actual Backup unlock](03-backup.md#verify-backup-kms-after-trust-recovery)
separately after recovery.

### Publish encrypted workload state

Only if state changed, run `make -C clusters/trust tofu-workload-plan`
again and require zero changes. Use the [shared publisher](../../runbooks/trust-opentofu-bootstrap.md#4-verify-and-publish)
once for `trust-workload.tfstate`.

```zsh
make -C clusters/trust tofu-workload-state-publish
```

**Verified 2026-12-20.** Trust passed 11/11 workload checks and 25/25
combined checks. Both plans were empty. The original deployment was
incremental. A combined first install with new state remains untested.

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
cluster. [OpenBao data recovery](../../../../runbooks/trust-openbao-restore.md)
uses its own snapshots and original share.
