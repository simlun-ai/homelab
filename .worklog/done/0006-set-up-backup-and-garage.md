# Set up Backup and Garage

Bring Backup online with encrypted storage and verify Garage as an S3
backup target before relying on it for persistent Pi workloads.

## Outcome and handoff

Completed on 2026-12-20 in [PR #95](https://github.com/simlun-ai/homelab/pull/95).
Backup passed all 34 smoke checks. A test object survived Garage pod
replacement on the encrypted mirror. Signed single-part and multipart
transfers passed over HTTPS with disposable data. The operator verified
Headlamp access and node metrics. Both OpenTofu roots have published
encrypted state.

The [backup coverage worklog](../todo/plan-other-backup-coverage.md) owns
client connectivity, configuration, retention and restore tests with real
workload data. The operator chose to investigate Garage and Backup Headlamp
certificate renewal failures if they occur. Neither first renewal was tested.

## Completed work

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

### Backup storage and networking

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

### Trust certificate publication and verification

- [x] Drive Trust certificate publishers, isolated OpenBao roles and smoke checks from a shared inventory. Garage is the first entry.
- [x] Review the Trust workload plan, bootstrap publisher access, apply and publish encrypted workload state.
- [x] Issue the Garage certificate on Trust and publish it to its scoped OpenBao path through the certificate factory.

### Backup ESO prerequisites and design

- [x] Keep ESO in Trust’s workload root and use the infrastructure root for the controller and CRDs in all other clusters.
- [x] Verify DNS resolution and HTTPS certificate validation for OpenBao from a Backup pod.
- [x] Inspect Backup's JWT issuer and public signing key metadata through authenticated cluster access.
- [x] Enroll and review the public signing keys and commit the issuer record.
- [x] Confirm token request and JWT login support in the pinned ESO provider source. Choose the audience and token lifetimes.
- [x] Define explicit read-only grants in Backup's consumer inventory and test shared validation.

### Configure Trust for Backup readers

- [x] Implement the dedicated JWT mount, role and policy preview and reconciliation through Trust's bootstrap.
- [x] Review the live preview and enable the Backup JWT auth mount.
- [x] Bind the Garage reader role to the expected issuer, audience and subject with a policy scoped to the Garage TLS entry.
- [x] Test removal of obsolete managed roles and policies on disposable OpenBao.
- [x] Verify the resulting role and policy without exposing credentials.
- [x] Document signing-key rotation, recovery after a cluster rebuild and how to revoke consumer access.

### Deploy ESO on Backup

- [x] Share Trust's pinned ESO chart and image references. Keep cluster-specific settings in Helm values.
- [x] Define ESO in Backup's infrastructure root. Disable unused cluster-wide resources and PushSecret processing.
- [x] Extend Backup smoke tests for the three ESO deployments and the SecretStore and ExternalSecret CRDs.
- [x] Review and apply the infrastructure plan. Verify ESO with the Backup smoke tests.
- [x] Add shared Make targets for publishing encrypted OpenTofu state on Trust and Backup.
- [x] Verify and publish Backup's encrypted infrastructure state.

### Configure the Garage certificate consumer

- [x] Define `clusters/backup/tofu-workload/` following Trust's layout with a separate encrypted state path and key ID.
- [x] Validate the root on the workstation, enroll the workload state key and verify independent recovery.
- [x] Publish the wrapped record in the private secrets repository and update the parent pin.
- [x] Define the Garage namespace, reader service account and scoped token-request RBAC.
- [x] Define the namespaced SecretStore and ExternalSecret. Map `tls.crt` and `tls.key` into a `kubernetes.io/tls` Secret.
- [x] Review the workload plan and apply it. Verify the store and synchronization status.
- [x] Share the authenticated `kubectl` target across Trust and Backup.
- [x] Keep Zsh completion caches out of the checkout when opening admin sessions for the comparison. Verify temporary startup directory cleanup in the shell tests.
- [x] Verify that plain `exit` after a failed or interrupted command closes Bash and Zsh admin sessions successfully while preserving explicit exit codes.
- [x] Compare the public certificate fingerprint on Backup with Trust's certificate without printing private key material.
- [x] Compare the live Garage reader role and ACL with the reviewed read-only configuration. Record the limits of this check.
- [x] Extend Backup smoke tests for reader grants, SecretStore readiness and TLS sync.
- [x] Publish the encrypted workload state.

### Provision Garage server secrets

- [x] Declare the RPC secret and administration token, their server reader and two ExternalSecrets.
- [x] Validate the inventory and test the policy changes, create-only seeding and Backup smoke checks offline.
- [x] Preview the two new reader grants, review the operator policies, bootstrap Trust and confirm an empty repeat preview.
- [x] Check the six entries, seed only the two new paths and verify repeat seeding changes nothing.
- [x] Review and apply the Backup workload plan, verify reader grants and ESO delivery, and publish encrypted workload state.

### Deploy Garage and verify the endpoint

- [x] Verify DNS and TCP connectivity to the shared Traefik listener from the operator workstation for initial testing.
- [x] Configure Backup's retained StorageClass for expansion and test the smoke check with the flag enabled, disabled and absent.
- [x] Confirm the infrastructure plan is empty and verify the live StorageClass allows expansion.
- [x] Check available space on `backup-data` and size the initial requests to leave at least 20% headroom.
- [x] Define [two standalone retained claims](../../docs/installation/03-backup.md#garage-storage-design) in the workload root so metadata and object storage can grow independently.
- [x] Extend the existing Garage chart with a single-node server, secret references and internal S3. Test the rendered chart, smoke suite and server offline.
- [x] Review and apply the workload plan. Check all 21 Backup smoke tests, layout capacity, writes to both mounts and encryption inheritance. Record the node ID, PV names, CSI handles and datasets.
- [x] Use a disposable bucket and scoped key to verify node identity and object persistence across pod replacement. Clean up the test and publish encrypted workload state.
- [x] Reference the local TLS Secret from Garage's Ingress using the shared Traefik class. Test the chart and HTTPS checks offline.
- [x] Review and apply the Ingress upgrade and run all 23 Backup smoke checks.
- [x] Verify the hostname, chain and served certificate at `s3.k8s-aux.simlun.se` from the operator workstation.
- [x] Verify signed single-part and multipart transfers over HTTPS with a disposable bucket and scoped key. Check SHA-256, clean up and publish the encrypted workload state.

### Deploy Headlamp on Backup

- [x] Share the chart and image pin, viewer permissions and pipe-only login command. Verify Trust's staged values and rendered resources offline.
- [x] Check the Trust workload plan for zero changes and sign in to [Trust Headlamp](../../docs/installation/trust-headlamp.md) with a fresh viewer token.
- [x] Point the local UniFi record for `headlamp-backup.k8s-aux.simlun.se` at the shared Traefik address `10.10.0.210` and verify DNS from the operator workstation.
- [x] Declare `workload-kv/backup/headlamp/tls` in the OpenBao inventory with the Trust certificate publisher and a dedicated Backup reader. Validate both directions of the consumer links.
- [x] Review the Trust workload plan and reader preview. Reconcile OpenBao access, deploy the publisher, check certificate publication and publish encrypted Trust workload state.
- [x] Review and apply the Backup namespace and reader plan, verify the token grant and SecretStore, then publish encrypted Backup workload state.
- [x] Configure the pinned upstream Headlamp release, ESO certificate sync and Traefik HTTPS route to the internal HTTP Service.
- [x] Test the rendered resources and extend smoke coverage for TLS delivery, routing, readiness, viewer permissions and HTTPS. Document deployment, recovery and renewal troubleshooting.
- [x] Review and apply the Backup application plan. Verify all 29 Backup smoke checks including Garage.
- [x] Compare the served certificate with the synchronized Secret and sign in with a one-hour viewer token. Confirm node and workload visibility, a clean workload plan and encrypted state publication.

On 2026-12-19, the shared v0.45.0 image index included both linux/arm64
and linux/amd64. Compared with `5367a02`, the Trust chart pin and staged
values were byte-identical. Helm v4.3.3 rendered the same ten resources
from the checksum-verified chart with the Trust context and pinned image.
The Trust workload plan showed no changes after the refactor at `275b4e7`.
The operator verified viewer login, workloads, nodes and metrics on Trust.
UniFi and workstation DNS returned `10.10.0.210` for Backup Headlamp and
the workstation reached the shared listener on TCP 443.

Offline checks validated 22 wrapped records and seven OpenBao declarations.
Helm rendered the Trust publisher for `backup/headlamp/tls` and a separate
Backup reader account, Role, RoleBinding and SecretStore. The existing
inventory-driven smoke checks cover both publishers and all three readers.
On 2026-12-19 at `3ceff22`, Trust reconciled only the two previewed
Backup reader changes, the `backup-eso-headlamp-tls` policy and
`headlamp-tls` JWT role. Readback matched the inventory and the next
preview was empty. Trust added the `cert-backup-headlamp` namespace and
publisher release. All 25 smoke checks passed, all seven OpenBao entries
were present and the repeat plan was empty. The operator published
`trust-workload.tfstate` serial 22 at `998b05069dde77a4d5b8675c9bb8482eb34acf08`.

Backup added only the `headlamp` namespace and its `openbao-readers`
release. All 23 smoke checks passed, including the reader grants,
SecretStores and Garage HTTPS. The repeat plan was empty. The operator
published `backup-workload.tfstate` serial 6 at `e332fe96f7b49475ce5f591ae622e3284f98c641`.

Helm v4.3.3 rendered ten Backup resources from the checksum-verified
v0.45.0 chart. An offline check verified the image digest, Backup context,
one-hour session, two viewer bindings, Service selector, HTTP probes and
both ESO template fields. The rendered Deployment, Service, Ingress and
ExternalSecret passed their smoke checks with simulated status. Trust's
staged values and render stayed byte-identical. Local BuildKit CI passed
with 479 tests. Both GitHub Actions runs passed at `c6c68a1`.

### Internal certificates and Backup metrics

- [x] Agree to use local cert-manager for internal service certificates in each cluster. Keep public DNS-01 issuance and Cloudflare credentials on Trust.
- [x] Share both chart pins and configure Backup cert-manager without ACME issuance. Verify staged Trust inputs, rendered Backup resources and smoke coverage offline.
- [x] Confirm an empty Trust infrastructure plan and review the two Backup additions.
- [x] Apply Backup cert-manager, check its workloads and APIs, verify no ACME issuers, confirm a clean plan and publish encrypted infrastructure state.
- [x] Configure Backup Metrics Server with the shared pin and local certificate. Verify the rendered resources and smoke coverage offline.
- [x] Deploy Metrics Server separately. Verify local issuance, APIService trust, node usage and Headlamp metrics before publishing the next infrastructure state.

Moving the cert-manager v1.21.2 and Metrics Server chart 3.14.0 pins
preserved all 22 staged Trust infrastructure files and both workload roots
byte for byte. Backup infrastructure gained only the cert-manager release
definition, pin and values. Helm v4.3.3 rendered the digest-verified chart
identically on Trust. The Backup render contained three Deployments, the
startup API check and six retained CRDs. The controller arguments disabled
ACME orders, challenges and both ACME request controllers. No Issuer,
ClusterIssuer or Secret appeared in the render.

The local wrapper could not verify swap protection. Pinned OpenTofu
v1.13.9 validated both sets of public infrastructure files separately
with cached providers and the backend disabled. Local BuildKit CI passed
all 482 tests, including simulated failures for unavailable deployments,
unestablished APIs and unexpected ACME issuers. Both GitHub Actions runs
passed at `ae8ec0e`.

Both infrastructure roots validated on the operator workstation. The
Trust plan was empty. Backup added only the cert-manager namespace and
release. All 31 checks passed, including readiness and absence of ACME
issuers. The repeat plan was empty. The operator published encrypted
`backup-infrastructure.tfstate` serial 11 at `d500f6ce71be6fd6671a08d96a7a859f509773b1`.

Compared with `ae8ec0e`, all existing staged files for both clusters and
both roots stayed byte-identical. Only Backup infrastructure gained the
Metrics Server release definition, values and pin. Both infrastructure
roots validated offline. Helm rendered the same 11 resources for Trust
and Backup from the checksum-verified chart with the v0.9.1 image digest.
All 34 Backup checks passed with simulated responses, including the
rendered Issuer, Certificate and APIService with simulated status and CA
injection. Local BuildKit CI passed all 486 tests. Both GitHub Actions
runs passed at `0f4a9b0`.

On 2026-12-20, Backup infrastructure validated and OpenTofu added only
`helm_release.metrics_server`. The [live checks](../../docs/installation/03-backup.md#backup-metrics-server-results)
confirmed local certificate issuance, APIService availability with TLS
verification and node usage for the viewer. All 34 smoke checks passed.
The operator confirmed CPU and memory usage for `backup-cp1` in Headlamp.
The repeat plan was empty. The operator published encrypted
`backup-infrastructure.tfstate` serial 12 at `1c6b4481b1321389b51d2e354298f8ea25c02d5d`.

### Operations and handoff

- [x] Extend Backup smoke tests for the services deployed during this task. Record the deployment, verification, and recovery steps in the runbook.
- [x] Hand off client network checks and workload backup and restore testing to the existing backup coverage task.

## Backup secret delivery with External Secrets Operator

Give Backup workloads a reusable way to read their own secrets from Trust's
OpenBao. Garage's TLS certificate is the first consumer. Future services
should be able to use the same pattern with their own identities and permissions.

### Current state and intended flow

Trust issued the production certificate for `s3.k8s-aux.simlun.se` and
published it to `workload-kv/backup/garage/tls`. All 24 Trust smoke checks
passed. Backup's shared Traefik listener is reachable at `10.10.0.210:443`.
ESO synced the certificate and [both server secrets](#garage-server-secrets)
on Backup. [Signed S3 transfers over HTTPS](#live-garage-https-verification)
passed through the Garage Ingress.

```text
Trust (verified)
  cert-manager → Kubernetes TLS Secret → ESO PushSecret → OpenBao KV v2
                                                              ↑
                                      HTTPS read with a short-lived token
                                                              │
Backup (ESO ready)                                            │
  ESO uses a namespaced SecretStore and ExternalSecret ─────────┘
    ↓
  Kubernetes TLS Secret in the garage namespace
    ↓
  Traefik terminates TLS for the Garage Ingress → Garage Service
```

### OpenTofu ownership

Backup and every other cluster except Trust manage the ESO controller and
CRDs in the **infrastructure root**. ESO provides a shared service for
workloads in those clusters.

Trust keeps the controller and CRDs in its **workload root** alongside
OpenBao because ESO is part of Trust's secret delivery workload.

On Backup, the **workload root** owns each consumer's namespaced resources,
including its service account, RBAC, SecretStore and ExternalSecret.

### Authentication

Trust's existing `trust-eso` Kubernetes auth mount validates identities
against Trust's own Kubernetes API. Keep that mount for Trust workloads.

For Backup, use a dedicated OpenBao JWT auth mount with Backup's public
service account signing keys. ESO requests a short-lived Kubernetes token
for the consumer's service account and a dedicated audience. OpenBao checks
the signature, issuer, audience and exact service account subject before
issuing a short-lived token with the consumer's policy.

This avoids storing persistent OpenBao credentials on Backup or requiring
OpenBao to contact Backup's Kubernetes API for each login. It also gives us
a pattern to review for Pi and Metal later. With local signature validation,
a previously issued JWT can remain valid until expiry after its service
account is deleted. Keep token lifetimes short and document key rotation.

Use the Vault provider in the pinned ESO version for JWT login to OpenBao.
Trust already uses this provider for publication. Backup only needs reads.

### Garage authorization

| Setting | TLS reader design |
| --- | --- |
| OpenBao endpoint | `https://bao.k8s-aux.simlun.se` |
| JWT auth mount | `backup-eso` |
| JWT audience | `backup-eso-garage-tls` |
| Requested Kubernetes JWT lifetime | 10 minutes |
| OpenBao token | 5-minute batch token without the default policy |
| ESO refresh interval | 5 minutes |
| Backup namespace | `garage` |
| Service account | `garage-tls-reader` |
| JWT subject | `system:serviceaccount:garage:garage-tls-reader` |
| OpenBao role | `garage-tls` |
| OpenBao policy | `backup-eso-garage-tls` |
| KV v2 entry | `workload-kv/backup/garage/tls` |
| KV data permission | Read only on `workload-kv/data/backup/garage/tls` |

Use namespaced RBAC so ESO can request a token for the designated reader.
The [consumer inventory](../../clusters/backup/openbao/consumers.json)
keeps the Garage TLS reader separate from the server reader. The [shared loader](../../scripts/homelab/openbao_consumers.py)
checks the path against the link to the
[Garage certificate declaration](../../secrets/openbao/workload-kv/backup/garage/tls.yaml).
The reader grant determines access independently of the publisher.
Trust has applied the TLS reader configuration. Backup's TLS service account, RBAC, SecretStore and ExternalSecret are deployed.

### Garage server secrets

[PR #97](https://github.com/simlun-ai/homelab/pull/97) centralized the
OpenBao inventory and [verified TLS delivery to Backup](../done/0004-centralize-openbao-secrets.md#live-workload-verification).
The [server declarations](../../secrets/openbao/workload-kv/backup/garage/)
specify 32 random bytes each, hex for RPC and base64url for administration.
Both use snapshot recovery. The new `garage-server` reader has two explicit
KV paths. The [Garage chart](../../clusters/backup/helm/charts/garage/templates/server-secrets.yaml)
maps them to separate Secrets. The `garage-tls` grant is unchanged.

Offline validation passed with 22 wrapped records and six OpenBao entries.
Local `CI_MOCK_SWAP=1 make ci` passed 361 parent and 91 component tests.
With a simulated TLS-only reader configuration, preview added just the
server policy and role. A disposable seed created both entries once and
preserved all values and versions on repeat.

On 2026-12-18 the operator completed the [live rollout](../../docs/installation/03-backup.md#provision-garage-server-secrets)
at `d9b1a0a`.

- Trust previewed only the `backup-eso-garage-server` policy and
  `garage-server` JWT role. A separate review confirmed that both operator
  policies gained metadata reads and only the seed policy gained permission
  to create the two entries. Bootstrap verified the Backup issuer, roles and
  policies against the inventory. A repeat preview reported zero operations.
- Only `admin-token` and `rpc-secret` were missing. The first seed created
  both and left Zot unchanged. All six entries then reported `PRESENT`.
  The repeat seed reported `0 created, 4 unchanged, 2 externally managed`.
- OpenTofu updated the `openbao-readers` and `garage` Helm releases in
  place with no additions or destroys. All 18 Backup smoke checks passed,
  including token grants, both SecretStores and synchronization of
  `garage-admin-token`, `garage-rpc-secret` and `garage-tls`.
- The operator published encrypted `backup-workload.tfstate` serial 2
  to `homelab-opentofu-state` on `main` at
  `23746ba66462b2b4e1371d0b7a4897cf0a8b721f`.

## Installation history

The [post-recovery KMS check](../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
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
for pool health, capacity, datasets, and snapshots. The operator used it
to [size Garage storage](#backup-volume-expansion-and-garage-capacity).

Backup's OpenTofu configuration validated with the locked providers and
the pinned LocalPV chart. The operator wrapped the infrastructure state key
and independently recovered it with the YubiKey. Private commit
`0b93c74` added the wrapped infrastructure record.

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
(region `garage`). Traefik terminates TLS at `10.10.0.210`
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
and TLS Secrets. Garage is the first consumer.

OpenTofu created the Traefik namespace and Helm release with no other
changes. All 11 smoke checks passed, and the operator workstation connected
to `10.10.0.210:443` over TCP.
The operator verified the encrypted envelope for `backup-infrastructure.tfstate`
at serial 7 and published it to the private state repository's `main` branch
in commit `5aa443d91ee18b5b76cb542d2e820354490d2a09`.

The gateway resolver and workstation both returned `10.10.0.210` for
`s3.k8s-aux.simlun.se`. The workstation reached TCP 443 by hostname.
The [signed HTTPS tests](#live-garage-https-verification) followed deployment of the Garage Ingress.

### Trust certificate publication

On 2026-12-13 the operator reconciled OpenBao publisher access. Trust
OpenTofu created only the `cert-backup-garage` namespace and Helm release.
Let's Encrypt validated `s3.k8s-aux.simlun.se` via DNS-01 and issued the
production certificate. ESO reported synchronization to
`workload-kv/backup/garage/tls` at 23:43:41 UTC. All 24 Trust checks passed.
The operator verified the encrypted `trust-workload.tfstate` envelope at
serial 21 and pushed commit `83c482f1b77da6c4a022e3a20e2fd1fb809363ee`
to `main` in `homelab-opentofu-state`.

### Backup ESO preflight

The temporary Backup pod resolved `bao.k8s-aux.simlun.se` to `10.10.0.200`
and verified HTTPS with HTTP 200 from initialized, unsealed OpenBao.
Backup advertised issuer `https://10.10.0.15:6443` and one RS256 key with
ID `TJSdFNcaC28ug-msw0WMckhljyGuoKAOwS3ZSZD_ZBE`.

The operator [enrolled the public key](../../docs/installation/03-backup.md#enroll-backups-public-signing-keys)
through Backup's authenticated API. The issuer and the key ID recomputed
from the 4096-bit RSA public key matched preflight. The
[public issuer record](../../clusters/backup/openbao/jwt-issuer.json) is in Git.

The reader bootstrap was tested against disposable OpenBao 2.7.3 with
Backup's public verification key. Creation, readback, a repeat plan with no
changes and removal of the test grant passed.

### Trust reader configuration

The operator reviewed four changes and applied them on Trust through
`openbao-secrets-bootstrap`. The `backup-eso` JWT mount, issuer and public
key, `backup-eso-garage-tls` policy and `garage-tls` role matched the inventory.
A second preview reported zero operations. ESO successfully read the TLS
entry.

On 2026-12-16 the operator ran `make -C clusters/trust openbao-eso-preview`
again. It reported zero planned operations. The managed role and ACL
matched Git. The role omits the default policy and its ACL grants only
`read` on `auth/token/lookup-self` and `workload-kv/data/backup/garage/tls`.
The operator accepted this configuration check in place of probing
effective permissions. The reader lacks `sys/capabilities-self` access.
We left its grants unchanged and attempted no writes or unrelated reads.

### Backup ESO installation

OpenTofu created the namespace and ESO 2.11.0 Helm release with no other
changes. All 12 Backup smoke checks passed, including the three deployments
and both reader CRDs. The operator published encrypted infrastructure
state serial 9 using `tofu-state-publish` at private commit
`2d830fa2d1fa7e7be12fda2da55761c3e1ef8187`.

### Backup workload root

Offline and workstation validation passed with the locked providers.
The operator enrolled the Backup workload state key and independently
recovered it with the YubiKey. The parent pins `secrets/wrapped` to private
`main` commit `27077dcfcdc7906a2649142798de6a9f8f48f8d3`.
The workload root now defines the Garage namespace and an `openbao-readers`
release. Helm rendered the expected ServiceAccount, Role and RoleBinding
for Garage and separate grants for two readers in a test namespace.
The shared chart now includes a SecretStore per reader. The Garage chart
maps one KV revision into the local TLS Secret. Both charts passed Helm lint
and their rendered ESO resources passed validation against the 2.11.0 CRDs.
Offline OpenTofu validation passed. The operator applied the reviewed plan.
OpenTofu created the namespace and both releases with no changes or deletions.
All 15 Backup smoke checks passed, including reader grants, SecretStore
readiness and Garage TLS synchronization.

On 2026-12-16 the operator used each cluster's `kubectl` Make target to
select only `tls.crt` from Trust's `cert-backup-garage/endpoint-tls` and
Backup's `garage/garage-tls` Secrets. After Base64 decoding, both leaf
certificates produced the same fingerprint with
`openssl x509 -noout -fingerprint -sha256`. No private key was printed.

```text
9F:74:E8:87:86:23:59:C2:57:2C:73:B3:07:30:CA:3B:CE:32:79:D6:F6:03:E8:03:6C:7E:7E:D5:A2:60:B7:EB
```

The [live Ingress check](#live-garage-https-verification) later confirmed
that Traefik served this same leaf.

The operator ran `make -C clusters/backup tofu-workload-state-publish`
and published encrypted `backup-workload.tfstate` serial 1 to
`homelab-opentofu-state`. The private repository's `main` branch matched
commit `c28ef5f28165f1830938d1398f8c405ac74f8b51` after publication.

### Backup volume expansion and Garage capacity

Commit `532d66d` made volume expansion explicit on `backup-zfs-retain`.
OpenTofu formatting and offline validation with the locked providers passed,
as did all 13 Backup smoke-suite tests, local CI and both GitHub Actions runs.
On 2026-12-18 the live infrastructure plan showed no changes because the
[provider already defaults to expansion](../../docs/installation/03-backup.md#install-and-verify-backup-zfs-localpv).
No apply or state publication was needed. All 18 Backup smoke checks passed,
including the live expansion setting. A PVC resize remains untested.

`make -C clusters/backup zfs-status` reported a healthy, unlocked mirror
with no snapshots and 7,851,199,344,640 bytes available on `backup-data`.
Budgeting `5Ti` for objects and `64Gi` for metadata leaves 2.08 TiB (29.1%)
of that space. Keep at least 20% headroom when sizing future increases.

### Garage server configuration and offline verification

The [workload root](../../clusters/backup/tofu-workload/garage.tf) passes
the two PVC names to chart `0.3.0`. Both claims have `prevent_destroy` and
defer binding until the pod is scheduled. Garage v2.4.1 runs as UID/GID
1000 with a read-only root filesystem. It takes both server credentials
from ESO-managed Secrets. The two Services expose S3 only. RPC and the
administration API bind to loopback. Before a manual layout upgrade,
[remove the single-node flag](../../docs/installation/03-backup.md#growing-garage-storage).

Offline checks on 2026-12-18 passed.

- Verified the image index and Linux AMD64 manifest. Helm lint and
  OpenTofu formatting and validation passed. A disposable plan using
  mocked providers checked claim sizes, class, access mode, deferred
  binding and the two names passed to Helm.
- In an isolated BuildKit step with networking disabled, ran the pinned
  Garage binary as UID/GID 1000 with the rendered configuration, temporary
  credentials and tmpfs storage. The readiness command passed. A signed
  upload and download succeeded with a bucket-scoped key. After a server
  restart the node ID and object bytes matched. Removed the test object,
  key and bucket.
- Local `CI_MOCK_SWAP=1 make ci` passed 368 parent and 91 component tests,
  including the staged Helm render and Backup smoke fixtures.

### Garage deployment and live persistence verification

The operator reviewed and applied the Backup workload plan at `1fa3ddf`.
OpenTofu created `garage-meta` and `garage-data`, upgraded the Garage Helm
release in place to chart `0.3.0` and destroyed nothing. All 21 Backup smoke
checks passed. The [runbook](../../docs/installation/03-backup.md#garage-deployment-and-persistence-results)
records the node ID, PV names, CSI handles, datasets and ZFS properties.

On 2026-12-19, the operator verified Garage v2.4.1 on `backup-cp1`.
Layout version 1 reported 5.0 TiB usable in `dc1`. Both retained filesystems
inherited encryption from `backup-data` and had their expected quotas.

After the [workstation Python setup](../../README.md#workstation-python),
the operator ran a one-off boto3 1.45.5 check with `make python` in a
Backup admin session. A one-hour key had read and write access only to
the disposable bucket. The test used a loopback port-forward to the
Garage Service, signed path-style requests in region `garage` and a
random 1 MiB object.

- Kubernetes replaced `garage-0` (UID `15c34797-7676-47fe-ab5e-cc2d4ef2d445`)
  with a ready pod (UID `4815f80e-f3df-4943-83d1-ce711672c5da`).
  The Garage node ID, PVC and PV UIDs and both CSI handles were unchanged.
- Both downloads matched the original SHA-256
  `20642b94fe560ffec1e727f6f789245f1733f0157caa031bddb24df7a68d21d6`.
  The test removed the object, key and bucket and closed the port-forwards.
- The operator published encrypted `backup-workload.tfstate` serial 4 to
  `homelab-opentofu-state` on `main` at
  `2da816b3d7db7112a3735f88171f7421fb9c3087`.

### Garage HTTPS configuration and offline verification

Chart `0.4.0` adds [one Ingress](../../clusters/backup/helm/charts/garage/templates/ingress.yaml)
on `websecure` for `s3.k8s-aux.simlun.se`. It references `garage-tls`
and routes only to `garage:3900`. The [TLS declaration](../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
links back to the template. The shared Traefik configuration is unchanged.

On 2026-12-19, Helm lint passed. Comparing the staged renders reproduced
the deployed `0.3.0` chart digest and confirmed all seven existing objects
were unchanged. The new digest is
`daa4acea8f2fe4fa11e46c9b3b46aac951fe39fef0e8bc0d1cdd5cd4628772c9`.
Local `CI_MOCK_SWAP=1 make ci` passed 468 tests and inventory validation.

An isolated BuildKit rehearsal used Traefik v3.8.1 with an equivalent
file-provider route, a temporary certificate and Garage v2.4.1 on tmpfs.
The anonymous HTTPS check received HTTP 403 with S3 `AccessDenied`.
Signed 1 MiB and 17 MiB transfers passed with boto3 1.45.5, including
a nested key containing a space, plus sign and non-ASCII character.
The 17 MiB test used 8 MiB parts and a ranged download with matching
SHA-256. Signed writes to keys containing `//` or `/./` returned
`AccessDenied`. Keep the shared path sanitization defaults.

A single `get_object` read of the multipart object failed checksum
validation both directly and through Traefik. The reported CRC32 matched
the CRC32 of the part checksums. Requesting `FULL_OBJECT` CRC32 on upload
returned `InvalidRequest`. Check the actual backup client's restore path
before relying on it.

### Live Garage HTTPS verification

On 2026-12-19 the operator completed the [HTTPS rollout](../../docs/installation/03-backup.md#garage-https-results)
at `921cb1c`. Both plans matched the reviewed chart digest. OpenTofu
upgraded only `helm_release.garage` from `0.3.0` to `0.4.0` in place
with no additions or destroys. All 23 Backup smoke checks passed,
including the S3-only route and anonymous HTTP 403 `AccessDenied`.

The `garage` Ingress used class `traefik` and reported `10.10.0.210`.
OpenSSL verified the chain
and hostname for `s3.k8s-aux.simlun.se`. The served SHA-256 fingerprint
matched the synced `garage-tls` leaf and the earlier Trust comparison.

From a Backup admin session on the workstation, the operator used
`make python` and boto3 to sign path-style requests in region `garage`
against the HTTPS endpoint. A one-hour key granted read and write access
only to the disposable bucket. Both downloads matched the original byte
counts and SHA-256 digests.

| Object | Upload | SHA-256 |
| --- | --- | --- |
| `single.bin` | 1 MiB, single part | `2f020cb02efd81a8e972c206cfb315816b4c8da9ec72924d06643f9de3568432` |
| `dir/space + unicode-å.bin` | 17 MiB, three parts (8 + 8 + 1 MiB) | `ceb41d4414eaaf686b2923e01262903c03c60fe0fb168a05f582dd8cdf151ad5` |

The multipart download used ranged reads with checksum verification
enabled. The [single-GET issue](#garage-https-configuration-and-offline-verification)
remains open. Cleanup removed both objects, the key and the bucket.
The operator published encrypted `backup-workload.tfstate` serial 5 to
`homelab-opentofu-state` on `main` at
`e079ea2af90118f7a9d2e802f6b1e806b75cdfc6`.

### Live Backup Headlamp verification

On 2026-12-19, the reviewed plan and apply at `c6c68a1` added only
`helm_release.headlamp`. The first follow-up kubectl command stopped
after the Backup identity prompt. The operator opened a Backup admin
session and retried verification without reapplying. The `headlamp-tls`
ExternalSecret was Ready and all 29 smoke checks passed, including Garage
and all six Headlamp checks.

OpenSSL verified the chain and hostname at `headlamp-backup.k8s-aux.simlun.se`
on Traefik at `10.10.0.210:443`. The served leaf certificate and the
synchronized Secret had the same SHA-256 fingerprint. The operator signed
in with a one-hour viewer token and saw `backup-cp1`, Garage and Headlamp
in the `backup` context. The repeat plan showed no changes. The operator
published encrypted `backup-workload.tfstate` serial 7 to
`homelab-opentofu-state` on `main` at
`25f06c42a4c4d40b147ffd78b3b0d44e6c112533`.

## Sources

- [Backup post-recovery KMS check](../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
- [Backup data mirror reboot verification](../../docs/installation/03-backup.md#verify-the-backup-data-mirror-after-reboot)
- [Production restore results](../../docs/experiments/trust/openbao-restore.md#4-restore-and-validate-production-openbao)
- [Installation roadmap](../../docs/installation/README.md#main-todo-list)
- [Certificate factory](../../docs/clusters.md#certificate-factory)
- [Trust certificate publication](../../docs/installation/trust-cert-manager.md#publish-the-garage-certificate)
- [Trust workload secrets](../../docs/installation/trust-workload-secrets.md)
- [Backup HTTPS preparation](../../docs/installation/03-backup.md#prepare-garage-https)
- [OpenBao JWT authentication](https://openbao.org/docs/auth/jwt/)
- [ESO Vault provider](https://external-secrets.io/latest/provider/vault/)
