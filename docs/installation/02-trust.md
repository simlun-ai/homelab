# 02 - Trust

Trust runs on [one Raspberry Pi](../inventory.md#trust) at `10.10.0.10/24`
on `k8s-aux` (VLAN 10). It can boot while OpenBao is down.

**Before KMS enrollment or installation**, check the Pi console for
`10.10.0.10` in maintenance mode. If it shows the old DHCP address
`10.10.0.246` or any other address, stop. Check VLAN 10 and boot the
[pinned early-network ISO](#prepare-boot-media) before continuing.

Each LUKS2 volume has its own unlock material. At boot, Talos sends
the sealed values to the [main coordinator](01-main-coordinator.md).

```text
Workstation + YubiKey
    | Unwraps the Trust node key locally and sends it over SSH
    v
Bootstrap KMS on ups-aux (10.10.0.5)
    | Unseals both values with the node key held in RAM
    | Returns the unsealed material over TLS
    v
Talos on trust-cp1
    +-- opens STATE (LUKS2)
    +-- opens EPHEMERAL (LUKS2)
          +-- local ZFS key --> trust-data (ZFS) --> OpenBao storage
```

The coordinator holds the node key only during the boot window.
ZFS reads its own key from `EPHEMERAL`. Keep the
[wrapped copy](#install-the-trust-zfs-key-on-the-pi) for recovery.

<a name="trust-pi-rebuild-checklist"></a><a name="clean-reinstall-and-openbao-recovery"></a>

Use this path for a new cluster and blank storage. For an existing Pi,
[operate Trust](../../runbooks/trust.md) or [start recovery](../../runbooks/trust-recovery.md)
before shutdown. Keep the original keys, state and disks.

## Prepare the operator workstation

Use the [workstation setup](../../README.md#workstation-setup) from step 01
with the private records checkout at the reviewed pin.

Check the [locked coordinator](../../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener).
Confirm both RPCs report locked. Leave the boot window closed.

## Prepare boot media

[Prepare the pftf/RPi4 v1.53 UEFI card](../../runbooks/trust-recovery.md#replace-the-firmware-card)
unless a working card is available. Use a separate USB disk for Talos.

The [early-network ISO](../../clusters/trust/talos/trust-cp1-early-network.schematic.yaml)
and [installed OS](../../clusters/trust/talos/trust-cp1-zfs.schematic.yaml)
both set the Pi's static address. The installed image also includes ZFS.
Identify the whole USB device by model, size and serial and unmount all
its partitions.

```zsh
lsblk -p -o NAME,SIZE,MODEL,SERIAL,TRAN,FSTYPE,MOUNTPOINTS
```

**This erases the selected USB disk.** The target verifies the ISO,
clears signatures with `sudo`, writes the image and compares the bytes.

```zsh
(
  printf 'Whole installer USB disk to erase: '
  read -r device && [[ -n "$device" ]] &&
    make -C clusters/trust iso-write DEVICE="$device"
)
```

Expect `ISO write and read-back verified`. With the Pi off, connect the
UEFI card, installer and **only the assigned OS SSDs**. Keep the Fanxiang
and Patriot data SSDs disconnected. Select the USB in UEFI Boot Manager.

### Pi installation preflight

Continue only when the console shows `10.10.0.10` in maintenance mode.
Use the trusted management path. Maintenance traffic is encrypted without
server authentication.

```zsh
(
  for resource in systeminformation disks discoveredvolumes
  do
    clusters/trust/bin/talosctl get "$resource" --insecure --nodes 10.10.0.10 -o yaml || exit 1
  done
)
```

- Match UUID `00d03115-0000-0000-1000-000089261f6e` and the exact
  Intenso and Silicon Power ATA links in the [OS selector](../../clusters/trust/talos/patches/nodes/trust-cp1/os-mirror.yaml)
  and [mirror assignments](../inventory.md#mirror-assignments). The
  [install selector](../../clusters/trust/talos/patches/nodes/trust-cp1/unattended-install.yaml)
  targets `md-name-talos:boot`. Stop on any mismatch or unexpected signatures.
- Check the early command line, `enabcm6e4ei0` at `10.10.0.10/24`, gateway
  and DNS `10.10.0.1`, time sync via `162.159.200.1` and KMS reachability.
  [Inspect the UKI](../../runbooks/trust.md#verify-early-networking-in-the-installer) for a changed image.

## Review and validate the config

Keep the KMS window locked. Validate the [rendered bundle](../../clusters/trust/talos/rendered/trust-cp1.yaml)
with disposable credentials. Expect strict metal validation to pass.

```zsh
make -C clusters/trust validate
```

<a name="first-enrollment-only"></a>

## Enroll the Pi KMS key

**On a rebuild**, [verify the original keys](../../runbooks/trust-recovery.md#verify-keys-before-a-rebuild)
and skip both enrollments. Continue with [full configuration validation](#validate-the-installation).

Only enroll a new KMS key if the registered Pi has never had one.
A replacement cannot unlock existing disks. Confirm the maintenance
address and UUID match, then [update the private checkout](../security/encrypted-record-storage.md#checkout-and-updates).

```zsh
make -C clusters/trust kms-enroll
```

Touch to wrap the new 32-byte key and again to verify independent recovery.
Push the ciphertext to the private repository and pin its revision in the
parent before installing disks. Stage any registration change on the
coordinator and verify TLS before opening a window.

<a name="talos-secrets-lifecycle-point-3"></a>

## Enroll and validate the Trust identity

Only create a Talos identity if Trust has never had one. If the record
is missing after previous use, [recover it](../../runbooks/trust-recovery.md#verify-keys-before-a-rebuild).
For first enrollment, use a clean, current private `main` checkout.

```zsh
make -C clusters/trust secrets-init
```

[Push the wrapped record and update the parent pin](../security/encrypted-record-storage.md#checkout-and-updates).

<a name="validate-the-installation"></a>

With KMS still locked, touch the YubiKey to recover the identity and
validate the full configuration in memory.

```zsh
make -C clusters/trust install-config-validate
```

## Apply the Trust install configuration

**This starts unattended installation on the selected OS mirror.**
The helper checks the maintenance UUID, recovers the existing Talos
identity and strictly validates the exact bytes it sends. Confirm the
disk identities yourself before opening the window.

```zsh
make -C clusters/trust kms-window-open &&
  make -C clusters/trust install-config-apply
```

Watch for completion on the console. An acknowledgment confirms acceptance
only. If it is lost, check the console before retrying. Remove the installer
after installation and boot from the mirror with the UEFI card in place.
If the finished install stalls at `psci: CPU3: killed`, power-cycle with
the installer removed and the window still open.
Set both OS SSDs ahead of PXE and check the physical USB adapter mapping.
Watch for both encrypted volumes to unlock. [Diagnose a stalled boot](../../runbooks/trust.md#console-and-boot-verification)
before retrying.

Once both system volumes unlock, close the window and confirm zero time
remaining and an empty authorization list.

```zsh
make -C clusters/trust -j1 kms-window-lock kms-window-status
```

## Kubernetes bootstrap and readiness

Confirm the OS mirror is healthy and both encrypted volumes are ready.
**Only for empty etcd**, bootstrap once with the existing Talos identity.
For an etcd restore, use the recovery path for that database instead.

```zsh
make -C clusters/trust bootstrap
```

<a name="open-an-admin-shell"></a>

### Verify the installed node

When the API is up, start a [Trust admin shell](../../runbooks/trust.md#open-an-admin-shell)
from a regular terminal in the repository root. Reuse an active Trust shell.

```zsh
make -C clusters/trust admin-session
```

Confirm the prompt shows `trust` before checking the node.

```zsh
talosctl read /proc/mdstat &&
  talosctl get volumestatus STATE -o yaml &&
  talosctl get volumestatus EPHEMERAL -o yaml &&
  kubectl get --raw=/readyz &&
  kubectl wait --for=condition=Ready node/trust-cp1 --timeout=5m &&
  kubectl -n kube-system get pods
```

Expect `[2/2] [UU]` with no recovery or resync, `ready` and `luks2` on
both volumes, `ok`, a Ready node and healthy system pods. Verify workload
DNS, pod-to-pod and ClusterIP networking.

For a rebuild or reboot, return to the procedure that requested this check.

<a name="reuse-the-encrypted-trust-data-mirror"></a><a name="recover-trust-data-on-the-workstation"></a>

## Commission new Trust storage

**Only for two confirmed blank data SSDs with no previous pool or key.**
For existing storage, [reuse the mirror](../../runbooks/trust-recovery.md#reuse-the-encrypted-trust-data-mirror)
or [recover data read-only](../../runbooks/trust-recovery.md#recover-trust-data-on-the-workstation).
Keep the data pair disconnected during the OS install.

### Enroll the Trust ZFS key

With the private submodule on clean, current `main`, run from the workstation.

```zsh
make -C clusters/trust zfs-key-enroll
```

Touch the YubiKey once to wrap and again to verify independent recovery
of the 32-byte key. If the record exists or the operation was interrupted,
stop and check `make -C clusters/trust zfs-key-verify`. [Push the ciphertext
and pin the private revision](../security/encrypted-record-storage.md#checkout-and-updates).

### Install the Trust ZFS key on the Pi

With Kubernetes ready, confirm `trust-cp1` and the verified
`secrets/wrapped/trust-data-zfs-r1.json` record. Deliver the key, then
shut down cleanly.

```zsh
make -C clusters/trust zfs-key-install &&
  make -C clusters/trust shutdown
```

Authorize key recovery separately even in an admin shell. The temporary
receiver checks the encrypted mount and accepts the key over Kubernetes
exec stdin. Expect `PASS: root-only ZFS key verified on encrypted EPHEMERAL.`
and namespace deletion. The root-owned file `/var/lib/trust-zfs/keys/data.key`
must be mode `0600`. After interruption inspect `trust-zfs-key-*` and
rerun `zfs-key-install` to verify the existing file. Stop on a mismatch.

Wait for the Pi to halt and remove power. For a rebuild, return to
[reconnecting the original mirror](../../runbooks/trust-recovery.md#reconnect-the-original-mirror)
here. For a new pool, attach the blank pair.

### Create the encrypted Trust data mirror

[Boot with KMS](../../runbooks/trust.md#console-and-boot-verification) and
return to the Trust admin shell. Check the ZFS extension, `/dev/zfs`, both exact
[ATA identities](../inventory.md#mirror-assignments) and capacities
(128,035,676,160 bytes each). Stop for any existing pool, partition,
signature or ambiguous device.

```zsh
talosctl get disks -o yaml &&
  talosctl get discoveredvolumes &&
  make -C clusters/trust zfs-status
```

**This writes both data disks.** Use a temporary privileged pod on
`trust-cp1` with the [pinned maintenance image](../../clusters/trust/versions.yaml)
and the host root mounted at `/host`. Check both device links again
inside the pod. Run the following command once in its shell.

```sh
chroot /host zpool create -o ashift=12 -m none \
  -O encryption=aes-256-gcm -O keyformat=raw \
  -O keylocation=file:///var/lib/trust-zfs/keys/data.key \
  trust-data mirror \
  /dev/disk/by-id/ata-Fanxiang_S101_128GB_26060780625001902 \
  /dev/disk/by-id/ata-Patriot_P220_128GB_P220HHBB251201003962
```

Remove the temporary pod and [reboot with KMS](../../runbooks/trust.md#console-and-boot-verification).
[Verify import and unlock](../../runbooks/trust.md#verify-trust-data-storage-after-a-reboot)
before deploying infrastructure.

## Deploy Trust infrastructure

Use one writer on `main` in the [private state checkout](../../runbooks/opentofu.md#prepare-the-state-checkout).
Clone it if missing. If state or a key already exists, [recover and verify it](../../runbooks/opentofu.md#choose-the-state-and-key)
before proceeding. Resolve partial applies and unpublished state before pulling.

**First enrollment only.** For a new root with no previous key or state,
run `make -C clusters/trust tofu-key-enroll`. Touch once to wrap the 32-byte
key and again for independent recovery. Push the record to the private
submodule, then [update and push the parent pin](../security/encrypted-record-storage.md#checkout-and-updates).

For first install or a rebuild, [prepare the dedicated DNS token](../../runbooks/trust-cert-manager.md#prepare-the-wrapped-token)
or recover its existing wrapped record. Deliver it separately once the
`cert-manager` namespace exists.

<a name="reconcile-the-running-talos-configuration"></a>

### Plan and apply infrastructure

Use the [Trust admin shell](../../runbooks/trust.md#open-an-admin-shell).
Confirm `trust-cp1` is Ready and schedulable and
[`trust-data`](../../runbooks/trust.md#verify-trust-data-storage-after-a-reboot)
is online and unlocked. If the control-plane `NoSchedule` taint remains,
[reconcile Talos](../../runbooks/trust.md#reconcile-the-running-talos-configuration)
first. Check the preview for unrelated changes.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/trust tofu-plan
```

Each plan and apply needs one YubiKey touch for the state
key. Outside an admin session, the Talos identity also needs
a touch. Keep your finger off during each no-touch check, tap when prompted
and lift after confirmation.

On an empty cluster with new state, expect **11 additions** across three
namespaces, six Helm releases and two StorageClasses.

Review [ZFS LocalPV, cert-manager, MetalLB and Metrics Server](../../runbooks/opentofu.md#trust-infrastructure).
Stop on unexpected changes, replacements or deletions. If the plan is empty,
skip apply and publication. Otherwise confirm the fresh plan at the prompt.

```zsh
make -C clusters/trust tofu-apply
```

### Verify and publish infrastructure

On first install or a rebuild, [deliver the DNS token](../../runbooks/trust-cert-manager.md#deliver-the-dns-token)
before running the checks, even if the infrastructure plan was empty.

Allow time for issuer registration and the first metrics sample. In the
Trust admin shell, all [infrastructure checks](../../runbooks/trust.md#smoke-test-the-running-installation) must pass,
including both issuers, MetalLB controller and speaker readiness, and node
metrics. The coordinator KMS window can stay locked.

```zsh
make -C clusters/trust smoke-test-infrastructure &&
  kubectl -n metallb-system get ipaddresspool/trust-services l2advertisement/trust-services -o yaml
```

Confirm `10.10.0.200-10.10.0.209`, `autoAssign: false` and an advertisement
for `trust-services`. On first install or after relevant changes, verify
[staging DNS-01 issuance](../../runbooks/trust-cert-manager.md#verify-staging-dns-01)
and [both storage policies](../../runbooks/opentofu.md#verify-the-trust-storage-policies) separately.

If apply or verification fails, [inspect state](../../runbooks/opentofu.md#recover-state) before
retrying. After successful verification **with changed state**, run
`make -C clusters/trust tofu-plan` again and require zero changes. Publish
the encrypted infrastructure state once.

```zsh
make -C clusters/trust tofu-state-publish
```

For a rebuild, return to [retained Zot registration](../../runbooks/trust-openbao-restore.md#restore-infrastructure-and-register-zot)
before applying workloads.

## Deploy Trust workloads

Confirm the addresses are free on VLAN 10. Add the UniFi A records in the
[release table](../../runbooks/trust-workloads.md#plan-and-apply).
Restrict TCP 443 to the intended clients. Check
[OpenBao client access](../network.md#openbao-client-access). Keep the
registry off the WAN. The [OpenBao listener](../../runbooks/trust-openbao-network.md)
binds all pod IPv4 interfaces before the Service has a ready endpoint.
Restrict access to the uninitialized API, including the pod IP, before
deployment. OpenBao and ESO must be able to start independently of Zot.
Check the [pinned KMS image and registrations](../../runbooks/talos-kms-adapter.md#prepare-the-image-and-backup-registration).

The [workload root](../../clusters/trust/tofu-workload/) installs all
releases together. If any state, keys or workload data already exist,
[check the recovery path](../../runbooks/trust-workloads.md) first.

**New root only.** With no prior state or key, use a clean private `main`
checkout. Touch once to wrap and again to verify independent recovery.

```zsh
git -C secrets/wrapped switch main &&
  git -C secrets/wrapped pull --ff-only &&
  make -C clusters/trust tofu-workload-key-enroll
```

[Push only the wrapped record and pin the private revision](../security/encrypted-record-storage.md#checkout-and-updates)
before relying on it.

### Plan and apply workloads

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C secrets validate &&
  make -C clusters/trust tofu-workload-plan
```

Plan and apply each need a YubiKey touch for the workload key. Outside a
Trust session the Talos identity also needs a touch. With infrastructure
ready and no previous workloads or state, expect **16 additions** across
seven namespaces and nine Helm releases. The DNS suffix is `.k8s-aux.simlun.se`.

Check [the expected releases and IPs](../../runbooks/trust-workloads.md#plan-and-apply).
Stop on unexpected changes, replacements or deletions. Skip apply and
publication for an empty plan. Otherwise review the new plan at the
confirmation prompt. If the apply fails, [inspect state](../../runbooks/opentofu.md#recover-state)
before retrying.

```zsh
make -C clusters/trust tofu-workload-apply
```

**During recovery**, [hold both schedules immediately](../../runbooks/trust-openbao-restore.md#hold-the-schedules),
even after a partial rollout. Skip initialization and seeding. On an update,
return to [workload operations](../../runbooks/trust-workloads.md#apply-the-reviewed-changes).

### First setup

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
   wrapped records and unseal](../../runbooks/trust-openbao-initialize.md#before-initialization).
   Verify [production HTTPS](../../runbooks/trust-openbao-network.md#verify-https-and-publish-state).
2. [Configure R2 and snapshot access](../../runbooks/trust-openbao-backup-operations.md#configure-the-backup-repository).
   Initialize only a new repository.
3. [Preview grants and bootstrap KV and ESO](../../runbooks/workload-secrets.md#deploy-and-bootstrap).
   Review the checked-in Backup issuer. Step 03 verifies it against the live
   Backup API. [Check and seed](../../runbooks/workload-secrets.md#check-and-seed)
   only after reviewing **every** missing entry. This includes Garage's
   generated credentials. Certificates and Transit use separate procedures.
4. [Verify Zot delivery](../../runbooks/trust-zot.md#enroll-the-publisher)
   and the [certificate publishers](../../runbooks/certificate-delivery.md#check-publication-on-trust).
   If Zot is empty, [publish the adapter image](../../runbooks/trust-zot.md#publish-the-first-image).
   Check the digest against the pin. Review any change in a separate plan.
5. [Enroll Backup Transit](../../runbooks/talos-kms-adapter.md#first-enrollment-only)
   **only if Backup has never used it**. For existing disks, recover the original
   key. [Configure adapter access](../../runbooks/talos-kms-adapter.md#configure-adapter-access),
   preserve the recovery check, verify the rollout and confirm snapshot
   coverage of the key before relying on Backup unlock.
6. [Sign in to Headlamp](../../runbooks/headlamp.md#trust)
   and verify viewer access and metrics.

### Verify and publish workloads

Allow DNS-01 issuance and ESO sync to finish. The [workload suite](../../runbooks/trust.md#smoke-test-the-running-installation)
requires a successful [scheduled backup and isolated restore](../../runbooks/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore).
Before the first scheduled runs, failures for missing receipts are expected.
Check both receipts once the schedules run. Manual Jobs cannot satisfy
these checks. If the admin shell expires, exit it and open a fresh one.

```zsh
make -C secrets check &&
  make -C clusters/trust smoke-test-workload
```

Every entry must be `PRESENT` and all workload checks must pass. After a changed
apply, repeat the plan. Only publish encrypted state if it reports no changes.

```zsh
make -C clusters/trust tofu-workload-plan
```

```zsh
make -C clusters/trust tofu-workload-state-publish
```

<a name="smoke-test-the-running-installation"></a>

For routine checks use the [combined smoke suite](../../runbooks/trust.md#smoke-test-the-running-installation).
Exit the Trust shell and continue with [03 · Backup](03-backup.md).
The first encrypted Backup boot tests the adapter against real disks.
