# Set up Backup and Garage

Bring Backup online with encrypted storage and verify Garage as an S3
backup target before relying on it for persistent Pi workloads.

## Next step

Plan Backup's ESO deployment and read-only access to the Garage TLS entry.
Review how Backup will authenticate to Trust before implementing the consumer.

## Plan

Update this checklist as results and operator decisions change the work.

### Backup foundation

- [x] Verify Backup unlocks `STATE` and `EPHEMERAL` through Trust's KMS after the Trust recovery exercise.
- [x] Bootstrap Backup Kubernetes and verify control-plane and node readiness.
- [x] Identify the two assigned Seagates by stable ID and verify their old signatures were cleared.
- [x] Upgrade Backup to Talos v1.14.8 with ZFS and verify the running module, OS mirror, and Kubernetes health.
- [x] Enroll the `backup-data` key, verify independent YubiKey recovery, and pin the private wrapped record.
- [x] Install the key on encrypted `EPHEMERAL` and verify its ownership, permissions, and contents.
- [x] Create the encrypted data mirror and add checks for its members, encryption, and key availability.
- [x] Add the shared Trust and Backup ZFS status report for pools, space, datasets, and snapshots.
- [x] Reboot Backup and verify the pool imports and unlocks automatically.

### Garage storage and deployment

- [x] Decide where Garage's metadata and object data will live on `backup-data`. Define how Kubernetes will mount and retain them. [Garage storage design](../../docs/installation/03-backup.md#garage-storage-design)
- [x] Enroll the Backup infrastructure state key, verify independent recovery, and pin the private wrapped record.
- [x] Preview and reconcile the full Backup Talos configuration, including workload scheduling.
- [x] Review the OpenTofu plan and apply the LocalPV driver and retained StorageClass.
- [x] Verify the driver and StorageClass with the Backup smoke test.
- [x] Verify and publish the encrypted Backup infrastructure state.
- [x] Choose the internal S3 endpoint, TLS termination, and credential scopes.
- [x] Configure MetalLB in the Backup infrastructure root using the shared chart pin.
- [x] Review the MetalLB plan, deploy the controller, speaker and L2 pool, and verify readiness.
- [x] Verify and publish the updated encrypted infrastructure state after the MetalLB retry.
- [x] Review MetalLB webhook readiness on first install for Trust and Backup.
- [x] Configure Traefik in Backup’s infrastructure root with a shared HTTPS address.
- [x] Review and apply Traefik and verify LAN reachability.
- [x] Verify and publish the encrypted Backup infrastructure state after deploying Traefik.
- [x] Verify UniFi DNS and TCP 443 from the operator workstation.
- [ ] Verify endpoint access from the intended backup clients.
- [ ] Provision separate Garage administration and RPC secrets and scoped S3 credentials.
- [ ] Deploy Garage through Backup's OpenTofu workload root. Verify its mounts, encryption inheritance, service readiness, and persistence of metadata and objects.

### Certificate delivery and acceptance

- [x] Drive Trust certificate publishers, isolated OpenBao roles and smoke checks from a shared inventory. Garage is the first entry.
- [x] Review the Trust workload plan, bootstrap publisher access, apply and publish encrypted workload state.
- [x] Issue the Garage certificate on Trust and publish it to its scoped OpenBao path through the certificate factory.
- [ ] Configure Backup ESO with read-only access to the Garage entry and verify the local TLS Secret.
- [ ] Verify the production certificate served by Traefik for Garage's HTTPS endpoint.
- [ ] Use a disposable bucket and scoped S3 credentials to upload and read back test data over HTTPS before using Garage for persistent Pi workloads.
- [ ] Verify on the first renewal that the replacement certificate reaches Backup and Garage serves it on the live endpoint.

### Operations and handoff

- [ ] Deploy Headlamp on Backup and verify access.
- [ ] Extend Backup smoke tests for the services deployed during this task. Record the deployment, verification, and recovery steps in the runbook.
- [ ] Hand off client configuration, retention, and restores with real workload data to the [backup coverage worklog](../todo/plan-other-backup-coverage.md) as persistent workloads come online.

## Status

In progress. The [post-recovery KMS check](../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
passed on 2026-12-11. After the cold boot of `backup-cp1`,
`install-status` reported `STATE` and `EPHEMERAL` ready with LUKS2.
All six Backup smoke checks passed on the same boot.
The [bootstrap PR](https://github.com/simlun-ai/homelab/pull/95) records the
verification and adds the bootstrap and readiness targets.
Kubernetes bootstrap and cluster health passed on 2026-12-11, including
node readiness, schedulability, kube-proxy, and CoreDNS.
The [live storage inventory](../../docs/installation/03-backup.md#inventory-the-data-disks)
matched both Seagate drives. Talos detected an existing ZFS signature with
the same label on each drive. That image had no ZFS extension.
The operator confirmed the contents of both assigned Seagates can be
discarded and requested that the disks be wiped before continuing.
The first Talos wipe attempt stopped during preflight before sending a wipe
request. The helper now accepts whole-disk entries without a parent.
On 2026-12-12, the retry cleared both Seagates. A fresh Talos inventory
showed both whole disks with empty signature fields and no child partitions.
The first v1.14.8 ZFS-enabled boot waited on `ext-zfs-service`. The upgrade
client reconnected, verified the booted image and encrypted OS mirror, and
wrote the reinstall record. All Kubernetes health checks passed.
On 2026-12-13, Talos confirmed the ZFS module document was already
present. All seven smoke checks passed, including the live ZFS module.
The operator enrolled the `backup-data` root key and independently
verified recovery with the YubiKey. Private `main` contains the wrapped
record at `cb9b9f3`, and the parent pins that commit.
On 2026-12-13, the [key delivery](../../docs/installation/03-backup.md#install-the-backup-zfs-key)
verified the node copy matches the wrapped key, is root-owned with mode
`0600`, and resides on encrypted `EPHEMERAL`. The temporary namespace was
removed.
On 2026-12-13, the [encrypted `backup-data` mirror](../../docs/installation/03-backup.md#create-the-encrypted-backup-data-mirror)
was commissioned on both Seagates and reported its key available. All
eight Backup smoke checks passed on the same boot.
On 2026-12-13, Talos verified a fresh boot of `backup-cp1`. The post-boot
smoke test passed all eight checks. The OS mirror was healthy, both
encrypted system volumes were ready, and `backup-data` was online with its
key available automatically.

Trust and Backup now share a read-only [ZFS status report](../../docs/installation/03-backup.md#inspect-zfs-storage)
for pool health, capacity, datasets, and snapshots. Live report output is
pending operator verification.

Backup's OpenTofu configuration validated with the locked providers and
the pinned LocalPV chart. The operator wrapped the infrastructure state key
and independently recovered it with the YubiKey. Private `main` contains
the wrapped record at `0b93c74`, and the parent pins that commit.

The operator previewed and applied the full rendered Talos configuration.
The installer configuration was updated and the control-plane
`NoSchedule` taint was removed. The post-apply check confirmed the live
configuration matched the repository, and the health check confirmed
`backup-cp1` was ready and schedulable.

OpenTofu created the `openebs-zfs` namespace, deployed the ZFS LocalPV
2.11.2 Helm release, and created `backup-zfs-retain`. The apply completed
with three additions and zero changes or destroys. All nine Backup smoke
checks passed, including CSI readiness and the retained StorageClass.
The operator verified the encrypted envelope for
`backup-infrastructure.tfstate`, serial 2, and published it to the private
state repository's `main` at commit `87a9a9af9f1ca3ee6ddcb1e99f159a543a5eba04`.

The operator approved path-style S3 at `https://s3.k8s-aux.simlun.se`
(region `garage`). Plan for Traefik to terminate TLS at `10.10.0.210`
with a local UniFi record and the factory certificate at
`workload-kv/backup/garage/tls`. Keep administration, RPC and metrics internal.
Use OpenBao and ESO for separate administration and RPC secrets, and
per-client bucket permissions with ownership reserved for administrators.

Trust and Backup use the shared OpenTofu runner and key helper.
Root profiles select the chart inputs and cluster credentials. LocalPV and
MetalLB pins live in `clusters/common/helm/pins/`. The first live Backup
plan after the refactor refreshed the LocalPV resources without drift.

The first apply installed the namespace and MetalLB v0.16.2. The webhook
refused connections and Helm rolled back the configuration release.
The operator verified encrypted state serial 4 and replanned. The retry
added only `backup-metallb-config`. All 10 smoke checks passed, including
the controller, speaker, reserved pool, L2 advertisement and LocalPV.
The operator verified the encrypted envelope for `backup-infrastructure.tfstate`
at serial 5 and pushed it to the private state repository's `main` branch
in commit `febbd2ec0f460e006ee474422401586dc605b6ef`.

The MetalLB readiness check uses a ping while the webhook starts
asynchronously. Keep the documented replan and retry procedure for first
install. Traefik is configured for TCP 443 on `10.10.0.210`. Workloads opt
in with `spec.ingressClassName: traefik` and own their namespaces, routes
and TLS Secrets. Garage is the first planned consumer.

OpenTofu created the Traefik namespace and Helm release with no other
changes. All 11 smoke checks passed, and the operator workstation connected
to `10.10.0.210:443` over TCP. Garage routing and TLS verification are pending.
The operator verified the encrypted envelope for `backup-infrastructure.tfstate`
at serial 7 and published it to the private state repository's `main` branch
in commit `5aa443d91ee18b5b76cb542d2e820354490d2a09`.

The gateway resolver and workstation both returned `10.10.0.210` for
`s3.k8s-aux.simlun.se`. The workstation reached TCP 443 by hostname.
TLS and S3 requests remain unverified.

### Trust certificate publication

On 2026-12-13 the operator reconciled OpenBao publisher access. Trust
OpenTofu created only the `cert-backup-garage` namespace and Helm release.
Let's Encrypt validated `s3.k8s-aux.simlun.se` via DNS-01 and issued the
production certificate. ESO reported synchronization to
`workload-kv/backup/garage/tls` at 23:43:41 UTC. All 24 Trust checks passed.
The operator verified the encrypted `trust-workload.tfstate` envelope at
serial 21 and pushed commit `83c482f1b77da6c4a022e3a20e2fd1fb809363ee`
to `main` in `homelab-opentofu-state`.

## Sources

- [Backup post-recovery KMS check](../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
- [Backup data mirror reboot verification](../../docs/installation/03-backup.md#verify-the-backup-data-mirror-after-reboot)
- [Production restore results](../../docs/experiments/trust/openbao-restore.md#4-restore-and-validate-production-openbao)
- [Installation roadmap](../../docs/installation/README.md#main-todo-list)
- [Certificate factory](../../docs/clusters.md#certificate-factory)
