# Operate Backup

`backup-cp1` runs Talos and Kubernetes on an encrypted OS mirror.
[Trust's KMS adapter](trust-talos-kms.md) unlocks `STATE` and `EPHEMERAL`.
A separate [ZFS key](../docs/installation/03-backup.md#install-the-backup-zfs-key) unlocks `backup-data`
for Garage.

For a reinstall, previously used disks or missing state, start with
[Backup recovery](backup-recovery.md). For routine configuration changes
use the existing [infrastructure](../docs/installation/03-backup.md#plan-and-apply-backup-infrastructure)
and [workload](../docs/installation/03-backup.md#deploy-backup-workloads) plans.
Skip enrollment. Apply and publish only reviewed changes.

Run from the repository root on the Backup LAN. Use the [prepared workstation](../README.md#workstation-setup)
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
See [interactive admin sessions](../docs/security/security.md#interactive-admin-sessions)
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

The [read-only report](trust.md#inspect-zfs-storage) shows all imported
pools, member health, capacity, filesystems, volumes and snapshots.

## Reconcile the running Talos configuration

After editing [native patches](../clusters/backup/talos/patches/), run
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
[Kubernetes admin certificate lifetime](../docs/security/security.md#kubernetes-admin-certificates).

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

Use the [shared upgrade procedure](talos-upgrade.md) for
an actual release or schematic change. Backup's [upgrade profile](../clusters/backup/talos/upgrade.yaml)
requires ZFS. Keep the Trust KMS adapter available through the reboot.
Review and commit the updated [install record](../clusters/backup/talos/release.json)
after verification.

### Refresh the maintenance ISO pin

Only when changing the maintenance assets, register the public schematic
and verify the amd64 installer manifest at the [tool version](../clusters/backup/versions.yaml).

```zsh
make -C clusters/backup installer-image SCHEMATIC=talos/backup-cp1.schematic.yaml
```

Commit the regenerated `.id` and `.amd64.image` files and refresh the
[ISO checksum](../clusters/backup/talos/backup-cp1.schematic.amd64.iso.sha256).
The maintenance media and installed release have separate pins.

## Growing Garage storage

Live PVC expansion remains untested. The infrastructure root sets `allow_volume_expansion = true` on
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

## Verify applications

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
Preserve the Host header and request path through [Traefik](../clusters/backup/helm/charts/garage/templates/ingress.yaml).
Avoid buffering middleware on signed requests.

For signed acceptance, use `make python` with boto3 and a disposable bucket
and short-lived read/write key as in the [internal test](#verify-the-garage-server).
Use `https://s3.k8s-aux.simlun.se`, SigV4, path-style addressing and region
`garage`. Keep TLS and checksum verification enabled. Verify a 1 MiB object
and a 17 MiB multipart object with 8 MiB parts. Include a nested key with
a space, plus sign and non-ASCII text. Compare the byte count and SHA-256
of each download to its original. Remove the objects, key and bucket.

- Use `upload_fileobj` and `download_fileobj` with an 8 MiB multipart
  threshold and chunk size for this test. A single boto3 1.45.5 `get_object` read of a
  Garage v2.4.1 multipart object can raise `FlexibleChecksumError` with
  the composite CRC32. Keep checksum verification enabled and use ranged
  downloads. Test each backup client's upload and restore behavior before use.
- Allow each part to finish within Traefik's default
  [60-second request read timeout](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/#opt-transport-respondingTimeouts-readTimeout).
  Avoid repeated slashes and standalone `.` or `..` path segments in keys.
  [Path sanitization](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/#sanitizepath)
  can change the signed path.

### Verify the Backup Headlamp certificate and login

Only after [checking the served certificate](#verify-both-https-certificates),
use the viewer account to verify the UI.

Open [Backup Headlamp](https://headlamp-backup.k8s-aux.simlun.se/).
Copy a one-hour token for the [shared viewer](../clusters/common/helm/values/headlamp-viewer.yaml)
directly to the clipboard. Keep it out of terminal output and logs.

```zsh
make -s --no-print-directory -C clusters/backup headlamp-login-token | pbcopy
```

Sign in, clear the clipboard and confirm the `backup` context shows
`backup-cp1` and Garage workloads. Check CPU and memory usage on the Nodes page.

## Infrastructure plan

<a name="install-and-verify-backup-zfs-localpv"></a>

| Component | Expected configuration |
| --- | --- |
| [ZFS LocalPV](../clusters/backup/tofu/zfs-localpv.tf) | `zfs-localpv` in `openebs-zfs`. The `backup-zfs-retain` class uses `backup-data`, `Retain`, `WaitForFirstConsumer` and [allows expansion](https://github.com/hashicorp/terraform-provider-kubernetes/blob/v3.5.0/kubernetes/resource_kubernetes_storage_class_v1.go#L67-L72). |
| [MetalLB](../clusters/backup/tofu/metallb.tf) | `metallb` in `metallb-system`, then `backup-metallb-config`. The control-plane speaker advertises assigned addresses from `backup-services` on VLAN 10 using Layer 2. Pool `10.10.0.210–10.10.0.219`, automatic allocation off. |
| [Traefik](../clusters/backup/tofu/traefik.tf) | After the pool, `traefik` in its own namespace requests `10.10.0.210` on TCP 443 only. Its IngressClass is non-default. The controller reads Secrets across all namespaces. |
| [External Secrets Operator](../clusters/backup/tofu/external-secrets.tf) (ESO) | Controller, webhook and certificate controller in `external-secrets` share a pinned image digest. [Values](../clusters/backup/helm/values/infrastructure/external-secrets.yaml) enable namespaced `SecretStore` and `ExternalSecret`, disable PushSecrets and cluster-wide variants, and set `rbac.serviceAccountTokenCreate: false`. |
| [cert-manager](../clusters/backup/tofu/cert-manager.tf) | Local issuance in `cert-manager`. [Values](../clusters/backup/helm/values/infrastructure/cert-manager.yaml) retain standard CRDs including Order and Challenge, with ACME controllers disabled. Only Trust has ACME issuers and the Cloudflare token. |
| [Metrics Server](../clusters/backup/tofu/metrics-server.tf) | After cert-manager, the release in `kube-system` uses a self-signed Issuer and Certificate. CA injection enables APIService TLS verification. [`--kubelet-insecure-tls`](../clusters/backup/helm/values/infrastructure/metrics-server.yaml) applies only to the kubelet connection. |

## Troubleshoot deployments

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
events and [check the retained claims](backup-recovery.md#original-garage-bindings)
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
After authorized rotation of either [Garage server credential](../clusters/backup/helm/charts/garage/templates/server-secrets.yaml),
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
