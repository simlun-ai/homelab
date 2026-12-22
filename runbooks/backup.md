# Operate Backup

`backup-cp1` runs Talos and Kubernetes on an encrypted OS mirror.
[Trust's KMS adapter](talos-kms-adapter.md) unlocks `STATE` and `EPHEMERAL`.
A separate [ZFS key](../docs/installation/03-backup.md#install-the-backup-zfs-key) unlocks `backup-data`
for Garage. After a complete shutdown, [start the coordinator and Trust first](startup.md).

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
| After the workload root is ready | `make -C clusters/backup smoke-test-workload` | 19 checks covering OpenBao readers, secret delivery, Garage S3 and administration, Headlamp and viewer access to metrics. |
| Routine verification | `make -C clusters/backup smoke-test` | All 36 checks in one session with one summary. |

Each read-only check reports pass or fail. A failure returns a nonzero exit
status. Both Garage and Headlamp must be deployed for the workload suite.
Two workload checks require the [pending Garage UI rollout](../.worklog/doing/garage-web-ui.md).
Run the [Garage system test](#verify-garage-https) separately to exercise writes.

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

## Upgrade Garage to v2.6.0

Backup completed this [upgrade](../.worklog/doing/garage-web-ui.md#live-upgrade-on-2026-12-22)
on 2026-12-22. Use this procedure only for a v2.4.1 installation with
disposable data. Expect a brief S3 outage while the single replica restarts.
[Garage v2.5.0](https://git.deuxfleurs.fr/Deuxfleurs/garage/releases/tag/v2.5.0)
rules out downgrading an upgraded node. The [Garage release](../clusters/backup/tofu-workload/garage.tf)
waits for readiness with automatic rollback disabled.

In a [Backup admin shell](#open-an-admin-shell), [check the server](#verify-the-garage-server).
Require a healthy node, layout version 1 and the [original bindings](backup-recovery.md#original-garage-bindings).
Before using chart 0.6.0, complete the [network and certificate checks](#check-the-garage-network-boundary).
Keep clients idle. Review the workload plan with a YubiKey touch.

```zsh
git -C ../homelab-opentofu-state pull --ff-only &&
  make -C clusters/backup tofu-workload-plan
```

Expect only an in-place update to `helm_release.garage` with `atomic`
changing to `false` and a new chart digest. Stop on any other resource
change, replacement or deletion. Review the fresh plan again at apply.

```zsh
make -C clusters/backup tofu-workload-apply &&
  kubectl -n garage rollout status statefulset/garage --timeout=5m &&
  make -C clusters/backup smoke-test
```

On failure, [inspect state and delivery](#troubleshoot-workload-delivery).
After all checks pass, compare the node ID, layout and both PVs with
the pre-upgrade results. Verify [signed transfers over HTTPS](#verify-garage-https)
before resuming clients. [Repeat the plan and publish changed state](../docs/installation/03-backup.md#publish-backup-workload-state)
only after a zero-change plan.

## Enable Garage administration

### Check the Garage network boundary

[Rollout is pending](../.worklog/doing/garage-web-ui.md). Garage shares the
Headlamp and S3 listener at `10.10.0.210:443`. Anyone who can reach that
address can request the UI and v2 API by hostname. Before rollout and again
afterwards, run this from a trusted LAN client and an untrusted network.

```zsh
nc -vz -w 5 10.10.0.210 443
```

Require a connection only from the trusted LAN. Check the firewall if the
untrusted client connects. Stop until access is restricted. Add the
[local DNS record](../docs/network.md#configure-on-the-unifi-gateway) and
[check resolution](../docs/installation/03-backup.md#check-dns-and-openbao-from-backup).
Traefik forwards HTTP to the internal Service. Cluster clients can connect
directly to port 3903, including unauthenticated health. Metrics require a token.

### Update an existing Garage v2.6.0 deployment

1. Review the [Trust workload plan and apply](trust-workloads.md#plan-and-apply).
   Expect only the `cert-backup-garage` Helm release to add the UI name to
   the existing certificate. [Check publication](certificate-delivery.md#check-publication-on-trust),
   run the Trust workload checks and [repeat the plan before publishing](opentofu.md#review-and-publish-changes).
2. Allow five minutes for Backup ESO to refresh. In the Backup admin shell,
   check the certificate served by the existing S3 route against both names.
   Require successful chain and hostname verification for each connection.

```zsh
(
  set -e
  for host in s3.k8s-aux.simlun.se garage.k8s-aux.simlun.se
  do
    openssl s_client -connect 10.10.0.210:443 -servername s3.k8s-aux.simlun.se \
      -verify_hostname "$host" -verify_return_error -brief </dev/null
  done
)
```

3. Review the [Backup workload plan and apply](../docs/installation/03-backup.md#deploy-backup-workloads).
   Expect only `helm_release.garage` to change in place from chart 0.5.0
   to 0.6.0 with a new digest. Keep automatic rollback disabled. Allow for
   a short S3 interruption while the single pod restarts.
4. [Verify the server](#verify-the-garage-server), original bindings and
   layout. Run [all smoke checks](#smoke-test-the-running-installation),
   [signed transfers](#verify-garage-https) and [browser checks](#verify-garage-administration).
   [Publish Backup workload state](../docs/installation/03-backup.md#publish-backup-workload-state)
   after the repeat plan shows zero changes.

## Growing Garage storage

[Live PVC expansion](../.worklog/todo/3-deferred/verify-garage-expansion.md) remains untested. The infrastructure root sets `allow_volume_expansion = true` on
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
   change with the existing metadata. [Garage v2.6.0 refuses to start in
   single-node mode after layout version 1](https://github.com/deuxfleurs-org/garage/blob/v2.6.0/src/garage/server.rs#L246-L270).

## Verify applications

For the dashboard, [verify Backup Headlamp and sign in](headlamp.md#backup).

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

From the repository root on the Backup LAN, run the [system test](../scripts/backup_garage_system_test.py).
It reuses a [Backup admin shell](#open-an-admin-shell) or prompts for a
YubiKey touch. It creates a temporary bucket and a one-hour key with read
and write access only to that bucket. Credentials stay in memory.

```zsh
make -C clusters/backup system-test-garage
```

Expect four `PASS` lines. The test signs path-style requests to
`https://s3.k8s-aux.simlun.se` with SigV4 in region `garage`. It keeps
TLS and checksum verification enabled and uses nested keys containing
a space, a plus sign and non-ASCII text.

1. The 1 MiB download matches the original byte count and SHA-256.
2. The 17 MiB multipart upload uses 8 MiB parts. The ranged download matches.
3. A single GET of the same multipart object also matches. This caught a
   composite CRC32 `FlexibleChecksumError` on v2.4.1. A fresh upload passed
   on v2.6.0 with boto3 1.45.5.
4. Cleanup removes both objects, the key and the bucket.

On failure the test attempts cleanup and exits nonzero. After an interruption
or cleanup error, check the printed `garage-check-…` name for leftover
resources before retrying. Key expiry alone leaves stored objects in place.

For troubleshooting, [check both certificates](certificate-delivery.md#verify-both-https-certificates).
Preserve the Host header and request path through [Traefik](../clusters/backup/helm/charts/garage/templates/ingress.yaml).
Avoid buffering middleware on signed requests.

- Test each backup client's upload and restore behavior before use.
- Allow each part to finish within Traefik's default
  [60-second request read timeout](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/#opt-transport-respondingTimeouts-readTimeout).
  Avoid repeated slashes and standalone `.` or `..` path segments in keys.
  [Path sanitization](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/#sanitizepath)
  can change the signed path.

### Verify Garage administration

[Compare the served and synced certificates](certificate-delivery.md#verify-both-https-certificates).
The workload checks require the root redirect and Garage sign-in page,
HTTP 403 on anonymous cluster status and HTTP 404 on health, metrics and
legacy routes. [Sign in with a fresh token](../docs/user-guide.md#garage-administration).
Confirm one healthy node, layout version 1 and access to the bucket list.
Avoid layout changes on the single-node deployment.

Sign out and close all private windows. To revoke access before expiry,
run this in a [Backup admin shell](#open-an-admin-shell). Enter only
the public `garage-ui-…` name printed by the helper. Check the name
carefully before pressing Enter. Revoke the named token even if clipboard delivery
failed after issuance.

```zsh
(
  read -r 'token_name?Garage UI token name: ' &&
    [[ "$token_name" =~ ^garage-ui-[0-9a-f]{20}$ ]] &&
    kubectl -n garage exec garage-0 -- /garage admin-token delete --yes "$token_name"
)
```

## Troubleshoot deployments

### Recover from a failed infrastructure deployment

Before retrying a partial apply, [check the Backup infrastructure state](opentofu.md#recover-state).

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

**Partial apply.** [Check the affected workload state](opentofu.md#recover-state)
before retrying. If a session expired after apply, open a fresh
shell and resume verification.

**Failed Garage upgrade.** Leave the namespace and both claims intact.
Once v2.6.0 has started, never run v2.4.1 against those volumes, including
via Helm rollback or an older checkout. Inspect pod events below and
[check the retained claims](backup-recovery.md#original-garage-bindings).
Correct the failure on v2.6.0 and review a fresh workload plan before retrying.

**Sync or routing failure.** In the Backup shell, inspect the rollout,
stores, ExternalSecrets and routing without printing Secret contents.

```zsh
kubectl -n garage get statefulset,pod,pvc,service,ingress,secretstore,externalsecret
kubectl -n garage get events --sort-by=.metadata.creationTimestamp
kubectl -n headlamp get deployment,service,ingress,secretstore,externalsecret
```

For failed JWT login, check the [issuer and reader grants](workload-secrets.md#backup-eso-reader-access).
For a missing or stale certificate, [check the Trust publishers and
compare both served certificates](certificate-delivery.md).
For a rotated Garage credential, [check delivery before restarting Garage](workload-secrets.md#rotate-workload-credentials).
