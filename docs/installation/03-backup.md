# 03 - Backup

Backup needs Trust running and OpenBao unsealed for every boot.
Each LUKS2 volume has its own unlock material. Talos sends the sealed
values to the [KMS adapter on Trust](../../runbooks/talos-kms-adapter.md).

```text
OpenBao Transit on Trust
    | Decrypts both values with Backup's Transit key
    v
Backup KMS adapter on Trust
    | Relays Talos requests to Transit
    | Returns the unsealed material over TLS
    v
Talos on backup-cp1
    +-- opens STATE (LUKS2)
    +-- opens EPHEMERAL (LUKS2)
          +-- local ZFS key --> backup-data (ZFS) --> Garage storage
```

The Transit key stays in OpenBao. ZFS reads its own key from `EPHEMERAL`.
Keep the [wrapped copy](#install-the-backup-zfs-key) for recovery.

<a name="verify-backup-kms-after-trust-recovery"></a>

This path assumes a new installation with blank disks. The installed
Seagates already hold data. For existing storage or a reinstall, start
with [Backup recovery](../../runbooks/backup-recovery.md). After a Trust
restore, [check KMS unlock](../../runbooks/backup-recovery.md#verify-backup-kms-after-trust-recovery).
For a running node, use [Backup operations](../../runbooks/backup.md).

Run from the repository root on the Backup LAN. Use the [prepared workstation](../../README.md#workstation-setup)
with the private `secrets/wrapped` checkout and touch the YubiKey when prompted.

## Review and validate the config

Validate the [rendered bundle](../../clusters/backup/talos/rendered/backup-cp1.yaml)
with disposable credentials and the recorded installer.

```zsh
make -C clusters/backup validate
```

Expect strict metal validation to pass. Match the [disk identities](../inventory.md#disk-identities)
by stable link. Only the Intel SATA SSD and Intenso USB SSD belong to
`talos:boot` (RAID1). The two 8 TB Seagates hold the separate data mirror.
Device names can change across boots.

Before installing, confirm OpenBao is unsealed and the
[KMS adapter](../../runbooks/talos-kms-adapter.md#deploy-the-adapter) is ready at
`kms-backup.k8s-aux.simlun.se` (`10.10.0.202:443`).

## Enroll and validate the Backup identity

Only create a Talos identity if Backup has never had one. If the record
is missing after previous use, [recover it](../../runbooks/backup-recovery.md#reinstall-the-os).
For first enrollment, [update the private checkout](../security/encrypted-record-storage.md#checkout-and-updates)
and start with a clean `main`.

```zsh
make -C clusters/backup secrets-init
```

[Push the wrapped record and update the parent pin](../security/encrypted-record-storage.md#checkout-and-updates).
Recover the identity and validate the full configuration in memory.

```zsh
make -C clusters/backup install-config-validate
```

Power off. Leave only the assigned Intel and Intenso OS disks connected
alongside the installer. Keep the Seagates disconnected until Kubernetes
is ready.

## Prepare the boot assets

The [maintenance ISO](../../clusters/backup/talos/backup-cp1.schematic.yaml)
boots the installer environment. Talos pulls the digest-pinned v1.14.8
installer from [`talos/release.json`](../../clusters/backup/talos/release.json).
Its [schematic](../../clusters/backup/talos/backup-cp1-zfs.schematic.yaml)
includes `siderolabs/zfs` and the rendered config loads the kernel module.
Both images set `10.10.0.15` on `eno1` before unlock, use `10.10.0.1` for
gateway and DNS, and include the [Intenso USB quirk](../inventory.md#disk-identities).

To write installation media, identify the spare whole USB disk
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
For unlock failures, [check Trust, time and registration](../../runbooks/talos-kms-adapter.md#verify-the-first-encrypted-backup-boot).
For a wait on `ext-zfs-service`, [check the kernel module](../../runbooks/backup.md#recover-a-boot-waiting-on-the-zfs-service).

## Bootstrap Kubernetes

**Only for empty etcd**, bootstrap once. Preserve any existing database
or recovery state. The helper verifies the hardware UUID first.

```zsh
make -C clusters/backup bootstrap
```

Check health even if the request was interrupted. Investigate before retrying.

```zsh
make -C clusters/backup cluster-health
```

Allow up to five minutes for etcd and Kubernetes. Require a healthy,
schedulable `backup-cp1`.

<a name="reuse-the-existing-backup-data-mirror"></a>

## Commission new Backup storage

**Only for first creation on two confirmed blank disks.** On a rebuild
[reuse the original mirror](../../runbooks/backup-recovery.md#reuse-the-existing-backup-data-mirror)
and skip this section.

Shut down cleanly, power off and attach both blank disks in their assigned
enclosures. Cold-boot with Trust available.

### Inventory the data disks

```zsh
make -C clusters/backup storage-inventory
```

Check the running ZFS extension, partitions and signatures. Match both
[Seagate enclosure links](../inventory.md#disk-identities) and capacities
(8,001,563,221,504 bytes each). Stop if either member is absent or ambiguous.

Both disks must be free of signatures and child partitions. Stop if
anything is present and [identify the pool](../../runbooks/backup-recovery.md#identify-the-existing-zfs-pool)
before proceeding.

### Enroll the Backup ZFS key

Only for a new pool without a prior key, run
`make -C clusters/backup zfs-key-enroll` with the private submodule on
up-to-date `main`. Touch the YubiKey twice for wrapping and independent
recovery of the 32-byte key. If a record exists or enrollment was
interrupted, run `make -C clusters/backup zfs-key-verify` and establish
which pool the record belongs to before continuing.

Push `backup-data-zfs-r1.json` in the private submodule and the updated
parent pin.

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
wrapped key. Stop on a mismatch. For an OS reinstall, return to
[reconnecting the original mirror](../../runbooks/backup-recovery.md#reconnect-the-original-mirror).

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

<a name="inspect-zfs-storage"></a>

### Verify the Backup data mirror after reboot

```zsh
make -C clusters/backup install-status cluster-health zfs-status
```

Require both encrypted system volumes ready and Kubernetes healthy.
Check the [ZFS report](../../runbooks/backup.md#inspect-zfs-storage) for `backup-data` and both members `ONLINE` without errors,
and `keystatus=available` on the encryption root. If the pool or key is
missing, stop and capture the console, inventory and report before any
manual import or unlock. Preserve the disks and original key.

<a name="open-an-admin-shell"></a><a name="reconcile-the-running-talos-configuration"></a>

## Deploy Backup infrastructure

The [Backup infrastructure root](../../clusters/backup/tofu/) installs all
six components together. Run from the repository root on the operator
workstation. Start a [Backup admin shell](../../runbooks/backup.md#open-an-admin-shell),
check that the prompt shows `backup` and keep it open.

```zsh
make -C clusters/backup admin-session
```

Confirm `backup-cp1` is Ready and schedulable and the [encrypted mirror](#verify-the-backup-data-mirror-after-reboot)
is online with its key available. If the control-plane `NoSchedule` taint
remains, [reconcile the Talos configuration](../../runbooks/backup.md#reconcile-the-running-talos-configuration)
first.

### Prepare the infrastructure state

Use the [private state checkout](../../runbooks/opentofu.md#prepare-the-state-checkout)
`../homelab-opentofu-state` on `main` with a single writer. Resolve pending
recovery or unpublished state before pulling. Keep plaintext in RAM.

If either state or key has existed, [recover it](../../runbooks/backup-recovery.md#restore-infrastructure-and-workloads)
before proceeding.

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

Review the [six components](../../runbooks/opentofu.md#backup-infrastructure)
in the plan, including LocalPV retention and the MetalLB address pool.

Stop on unexpected changes, replacements, deletions or any request for
Cloudflare credentials. For an empty plan, skip apply and publication,
and run the [verification checks](#verify-and-publish-backup-infrastructure).
Otherwise review the fresh plan at the apply prompt before confirming.

```zsh
make -C clusters/backup tofu-apply
```

<a name="backup-metrics-server-results"></a>

### Verify and publish Backup infrastructure

Wait for certificate issuance and API registration. Expect CPU and memory
values for `backup-cp1` and a successful LAN connection. All infrastructure
checks must pass.

```zsh
kubectl -n kube-system wait --for=condition=Ready --timeout=120s \
  issuer.cert-manager.io/metrics-server-issuer certificate.cert-manager.io/metrics-server &&
  kubectl wait --for=condition=Available --timeout=120s apiservice/v1beta1.metrics.k8s.io &&
  kubectl top nodes &&
  make -C clusters/backup smoke-test-infrastructure &&
  nc -vz -w 5 10.10.0.210 443
```

If apply or verification fails, [inspect the failure](../../runbooks/backup.md#recover-from-a-failed-infrastructure-deployment)
before retrying. After successful verification, **only if state changed**,
run `make -C clusters/backup tofu-plan` again and require zero changes.
Then publish the encrypted infrastructure state to the private repository's
`main` branch. The [publisher](../../scripts/tofu_publish.py) checks the
envelope, key ID and, for existing state, lineage and increasing serial.

```zsh
make -C clusters/backup tofu-state-publish
```

<a name="recover-garage-bindings"></a><a name="garage-deployment-and-persistence-results"></a>

For a rebuild, [recover the original Garage bindings](../../runbooks/backup-recovery.md#restore-infrastructure-and-workloads)
before deploying workloads.

<a name="garage-storage-design"></a><a name="growing-garage-storage"></a>

## Prepare the Backup workload root

[Garage and Headlamp share one OpenTofu root](../../clusters/backup/tofu-workload/).
Review [Garage storage](../garage-storage.md) and check available space.
Keep at least 20% headroom, including when [growing a claim](../../runbooks/backup.md#growing-garage-storage).
Resolve pending recovery or unpublished state before pulling.

**First enrollment only.** For a new root without previous state or key,
run `make -C clusters/backup tofu-workload-key-enroll`. Touch the YubiKey
for wrapping and independent recovery. Push the record in the private
submodule and the updated parent pin before use. If interrupted after
writing the record, verify it with `tofu-workload-key-verify`.

<a name="prepare-garage-https"></a>

### Check DNS and OpenBao from Backup

[Check the trusted LAN boundary](../../runbooks/backup.md#check-the-garage-network-boundary)
before enabling administration. Point all three [UniFi A records](../network.md#configure-on-the-unifi-gateway)
at `10.10.0.210`. In a [Backup admin shell](../../runbooks/backup.md#open-an-admin-shell),
confirm the gateway and workstation return that address and TCP 443 connects.

```zsh
(
  set -e
  for host in s3.k8s-aux.simlun.se garage.k8s-aux.simlun.se headlamp-backup.k8s-aux.simlun.se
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
For first enrollment, a verified rebuild or [planned rotation](../../runbooks/workload-secrets.md#backup-eso-reader-access),
read the current public keys through the authenticated Backup API.

```zsh
make -C clusters/backup eso-issuer-enroll &&
  git diff -- clusters/backup/openbao/jwt-issuer.json
```

The command replaces the local record only. Review the issuer and every
key ID before committing. Investigate unexpected changes. Keep old and
new valid keys overlapping during rotation.

<a name="publisher-and-reader-verification"></a>

### Review Backup reader access

Keep the Backup shell open. In a separate [Trust admin shell](../../runbooks/trust.md#open-an-admin-shell)
with OpenBao unsealed, [list the inventory and preview reader changes](../../runbooks/workload-secrets.md#deploy-and-bootstrap).
Pause before bootstrap to compare the preview with the
[consumer inventory](../../clusters/backup/openbao/consumers.json).

Check the `backup-eso` JWT mount, issuer keys and `backup-eso-<role>`
audiences. Each [namespaced RoleBinding](../../clusters/common/helm/charts/openbao-readers/)
grants the ESO controller permission to request tokens for just that reader.
Token automounting is disabled on all three reader accounts.

### Publish both certificates from Trust

Review the [operator policies](../../runbooks/workload-secrets.md#inventory-policies)
and publisher policies even with an empty reader preview.
On first setup, after a restore or when grants change, [reconcile access](../../runbooks/workload-secrets.md#reconcile-reviewed-grants).
Bootstrap verifies the resulting reader grants against the inventory.

Step 02 deploys both publishers on Trust. The Garage certificate covers
both S3 and administration. Wait for [DNS-01 and ESO publication](../../runbooks/certificate-delivery.md#check-publication-on-trust).
In the Trust shell, expect an empty plan. All workload checks must pass. Stop
and [review any changes](../../runbooks/trust-workloads.md#plan-and-apply) separately.

```zsh
make -C clusters/trust tofu-workload-plan &&
  make -C clusters/trust smoke-test-workload
```

### Provision Garage server secrets

Run `make -C secrets check` and touch the YubiKey when prompted. The check
exits nonzero for missing entries. Both TLS entries must be `PRESENT`.
For missing certificates, [check the publishers](../../runbooks/backup.md#troubleshoot-workload-delivery).
Stop on `RECOVER` or `ERROR`. Never regenerate a previously used credential.
The static admin token has full access and no expiry. Keep both values internal.

The [inventory](../../secrets/README.md) includes the Garage server
credentials. Step 02 seeds eligible entries across the whole inventory.
If a value is missing, establish its history. [Seed only confirmed first
creations](../../runbooks/workload-secrets.md#check-and-seed) and
require every entry `PRESENT`. Never reseed during recovery.

## Deploy Backup workloads

For a reinstall, [recover the original Garage bindings](../../runbooks/backup-recovery.md#restore-infrastructure-and-workloads)
before applying. For an image change, [check rollback compatibility](../../runbooks/backup.md#review-a-garage-upgrade).

After [preparing both workloads](#prepare-the-backup-workload-root), return
to the [Backup admin shell](../../runbooks/backup.md#open-an-admin-shell). Start a new one if it expired.
Plan and apply each require a YubiKey touch for the workload state key.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-workload-plan
```

For a first deployment with new workload state, expect **eight additions**. Review
both namespaces, their [reader releases](../../clusters/backup/tofu-workload/openbao-readers.tf),
the two [retained claims](../garage-storage.md#garage-storage-design) and both application releases.

| Release | What to check |
| --- | --- |
| [Garage](../../clusters/backup/tofu-workload/garage.tf) | One [StatefulSet replica](../../clusters/backup/helm/charts/garage/templates/statefulset.yaml) with `--single-node`, both expected mounts and the pinned image. Traefik routes S3 to `garage:3900` and the separate UI and v2 API host to `garage-admin:3903`. Keep RPC on loopback. |
| [Headlamp](../../clusters/backup/tofu-workload/headlamp.tf) | Pinned image, `backup` context and [viewer bindings](../../clusters/common/helm/values/headlamp-viewer.yaml). [Traefik terminates TLS](../../clusters/backup/helm/values/workloads/headlamp.yaml) and forwards HTTP to `headlamp:80`. |

Stop on unexpected changes, replacements or deletions. Never accept new
claims for existing Garage data. Empty metadata can initialize a different
node. If the plan is empty, skip apply and publication. Otherwise review
the fresh plan at the confirmation prompt.

```zsh
make -C clusters/backup tofu-workload-apply
```

<a name="backup-workload-results"></a>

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

All Backup workload checks must pass. The suite inspects reader grants, stores and sync
status without retrieving Secret values. It checks the Garage pod image
against the chart version and digest, Garage storage, both
rollouts, Services, HTTPS routes and viewer permissions including node
metrics. Expect anonymous S3 `GET /` to return 403 with `AccessDenied`
and region `garage`, and Headlamp to return 200. The Garage UI must load,
deny anonymous cluster status and exclude health, metrics and legacy routes.

<a name="verify-both-https-certificates"></a><a name="verify-the-garage-server"></a>

If an apply or sync fails, [inspect state and delivery](../../runbooks/backup.md#troubleshoot-workload-delivery)
before retrying. Complete these checks in the Backup shell.

<a name="verify-garage-https"></a><a name="garage-https-results"></a>

1. [Compare both served certificates](../../runbooks/certificate-delivery.md#verify-both-https-certificates)
   with the synced leaves.
2. [Verify Garage](../../runbooks/backup.md#verify-the-garage-server), record the
   node ID and volume bindings, and check a disposable object survives pod replacement.
3. Run the [Garage system test](../../runbooks/backup.md#verify-garage-https)
   to verify signed uploads, managed downloads and single GETs for both object sizes.
4. [Verify Garage administration](../../runbooks/backup.md#verify-garage-administration)
   including sign-in and revocation.
5. [Sign in to Headlamp](../../runbooks/headlamp.md#backup)
   and check workloads and node metrics.

### Publish Backup workload state

If the Backup apply changed state and both applications passed verification,
run `make -C clusters/backup tofu-workload-plan` again. Require zero changes
before publishing the encrypted `backup-workload.tfstate` to private `main`.

```zsh
make -C clusters/backup tofu-workload-state-publish
```

<a name="smoke-test-the-running-installation"></a>

Exit both admin shells. For subsequent checks use the
[Backup smoke suite](../../runbooks/backup.md#smoke-test-the-running-installation).
