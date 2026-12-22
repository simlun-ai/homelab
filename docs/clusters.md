# Clusters

Trust and Backup run Kubernetes on Talos Linux. [Pi][pi-work] and [Metal][metal-work] are planned for Talos Linux.

See the [network overview](network.md) for VLANs, IP allocations, and the CNI and load balancer plan. See [inventory.md](inventory.md) for hardware and disk assignments, [layout.md](layout.md) for tool scopes and provisioning, and [security.md](security/security.md) for secret handling and encryption.

Trust and Backup each run Headlamp and use local cert-manager to issue TLS
certificates for [Metrics Server](../runbooks/headlamp.md#cpu-and-memory-metrics).
[Pi][pi-work] and [Metal][metal-work] also plan to run Headlamp and cert-manager.
Trust remains the only Kubernetes cluster with Cloudflare credentials and
ACME issuers for [publicly trusted certificates](#certificate-factory).

## Trust

Trust runs workloads on its single control-plane node, `trust-cp1`. All other clusters depend on its services. Bootstrap, disk unlock, and OpenBao recovery use independently available credentials. Workloads that start after OpenBao can use its [workload secret delivery](../runbooks/workload-secrets.md).

| Function | Components |
| --- | --- |
| Ingress | Traefik. Trust's [MetalLB Layer 2 configuration](../runbooks/trust-openbao-network.md#metallb-and-dns) covers `10.10.0.200`–`10.10.0.209`. The [OpenBao workload](../runbooks/trust-workloads.md) requests `10.10.0.200` for its HTTPS Service. The [HTTPS listener](../runbooks/trust-openbao-network.md) passed the client test from the operator workstation. [Pi][pi-work] and [Metal][metal-work] client checks are deferred until their VLANs are set up. |
| Storage | Talos boots from MD RAID1. ZFS LocalPV uses the separate encrypted [`trust-data` mirror](../runbooks/trust-recovery.md#reuse-the-encrypted-trust-data-mirror). The [inventory](inventory.md#mirror-assignments) identifies all four SSDs. |
| Observability | The [Pi rollout][pi-work] includes sending Trust metrics to the [central monitoring stack](#central-monitoring). |
| Secrets | OpenBao for application/service secrets and Transit-backed disk-key wrapping through the deployed Backup Talos KMS adapter. |
| Image registry | [Zot](../runbooks/trust-zot.md) is deployed on Trust's encrypted ZFS data mirror and serves the ARM64 KMS adapter. [Registry mirroring](../.worklog/todo/3-deferred/evaluate-registry-mirrors.md) is under consideration. |
| Certificates | [cert-manager with Let's Encrypt and Cloudflare DNS-01](../runbooks/trust-cert-manager.md) is installed in Trust infrastructure, with both issuers ready and staging DNS-01 issuance verified. The [certificate factory](#certificate-factory) published the production Garage certificate to OpenBao. |

Trust Kubernetes hosts the [Backup Talos KMS adapter](../runbooks/talos-kms-adapter.md).
Separate [adapters](security/security.md#talos-kms-adapter) for [Pi][pi-work] and [Metal][metal-work]
will use the same OpenBao Transit backend for system-volume unlock. Trust
uses its independent
[YubiKey-backed KMS](security/security.md#trust-bootstrap-kms) on `ups-aux`.

OpenBao storage, backups, and recovery are specified in [backup-and-restore.md](backup-and-restore.md#openbao-online-backups).

### Certificate factory

Trust is the central DNS-01 certificate issuer for the homelab. Trust
[verified production publication](../runbooks/certificate-delivery.md#check-publication-on-trust)
for `s3.k8s-aux.simlun.se` on 2026-12-13. Each cross-cluster certificate
has one [OpenBao declaration](../runbooks/certificate-delivery.md#add-a-publisher)
that supplies the publisher configuration, scoped write policy and
Trust smoke checks. Delivery works in three steps.

1. A cert-manager `Certificate` in Trust requests issuance through the shared
   Let's Encrypt issuer. cert-manager maintains the certificate chain and
   private key in a Kubernetes TLS Secret and updates it on renewal.
2. External Secrets Operator in Trust uses a `PushSecret` for that
   certificate to publish the TLS Secret's chain and private key to OpenBao.
3. External Secrets Operator in the consuming cluster uses an
   `ExternalSecret` to read that entry and maintain a local Kubernetes TLS
   Secret for the service.

Garage's HTTPS endpoint on Backup is the first consumer. OpenBao's own
HTTPS certificate comes directly from cert-manager in Trust so that bringing
up OpenBao does not depend on reading from it. The coordinator KMS certificate
continues to use its independent [Certbot flow](../runbooks/trust-kms-cloudflare.md).

The Garage publisher has its own role scoped to `workload-kv/backup/garage/tls`.
Trust verified the [Backup reader role](../runbooks/workload-secrets.md#backup-eso-reader-access)
and its read-only policy for this entry. [ESO is ready on Backup](installation/03-backup.md#plan-and-apply-backup-infrastructure).
Backup's [reader and TLS sync](installation/03-backup.md#verify-backup-workloads)
passed the initial smoke checks. The leaf certificate fingerprints matched
on Trust, Backup and Traefik. See the [delivery checks](../runbooks/backup.md#troubleshoot-workload-delivery)
to troubleshoot certificate delivery.

## Backup

Single-node cluster on the [Lenovo ThinkCentre M93p Tiny](inventory.md#backup). Its installed RAID1 OS mirror passed the [encrypted boot check after Trust recovery](../runbooks/backup-recovery.md#verify-backup-kms-after-trust-recovery). [Kubernetes bootstrap and readiness](installation/03-backup.md#bootstrap-kubernetes) passed on 2026-12-11. The [encrypted `backup-data` ZFS mirror](installation/03-backup.md#verify-the-backup-data-mirror-after-reboot) imported and unlocked automatically after reboot on 2026-12-13. [ZFS LocalPV](installation/03-backup.md#plan-and-apply-backup-infrastructure) is ready on `backup-data`. Smoke checks confirmed the `Retain` policy and volume expansion setting on `backup-zfs-retain`.

[Garage v2.6.0](installation/03-backup.md#deploy-backup-workloads) runs
as one replica. Its [retained volumes](garage-storage.md#garage-storage-design)
hold metadata (`64Gi`) and object data (`5Ti`) on the encrypted mirror.
[Internal S3 verification](../runbooks/backup.md#verify-the-garage-server)
on TCP 3900 confirmed that the node identity and object survived pod replacement.
The [upgrade](../runbooks/backup.md#upgrade-garage-to-v260) preserved the
node ID, layout and both volume bindings. RPC stays on pod loopback.
Backup's [Garage server reader](installation/03-backup.md#provision-garage-server-secrets)
synced the RPC secret and administration token into separate Kubernetes
Secrets. The TLS reader keeps its certificate-only grant.

The [Traefik listener](installation/03-backup.md#plan-and-apply-backup-infrastructure)
at `10.10.0.210:443` terminates TLS using the certificate from Trust's
[certificate factory](#certificate-factory). The Garage Ingress routes
`s3.k8s-aux.simlun.se` to S3 only. The operator workstation
[verified signed transfers over HTTPS](../runbooks/backup.md#verify-garage-https).

Trust issues one certificate for both Garage hostnames. On 2026-12-22,
the operator [verified automatic certificate delivery and browser access](../.worklog/done/0020-garage-web-ui.md#live-ui-rollout-on-2026-12-22).
Chart 0.6.0 routes the UI and v2 admin API at `garage.k8s-aux.simlun.se`
through Traefik to `garage-admin:3903` over HTTP.
The LAN firewall controls access to the shared
listener. Clients on the cluster network can reach the admin port directly.
[Operator logins](user-guide.md#garage-administration) grant full Garage
access for one hour.
The [backup plan](backup-and-restore.md#other-backup-coverage) leaves [clients and retention schedules](../.worklog/todo/1-planned/plan-other-backup-coverage.md) open.

[Backup Headlamp](../runbooks/headlamp.md#backup) shares
the Traefik listener with Garage. Traefik terminates HTTPS for
`headlamp-backup.k8s-aux.simlun.se` and forwards HTTP to `headlamp:80`.
ESO uses a dedicated reader in the `headlamp` namespace to synchronize the
[certificate published by Trust](../secrets/openbao/workload-kv/backup/headlamp/tls.yaml).
The operator verified viewer access to the node and workloads.

[Backup cert-manager](installation/03-backup.md#plan-and-apply-backup-infrastructure)
is running without ACME issuers. Garage and Headlamp receive their HTTPS
certificates from Trust through OpenBao. The Kubernetes API server verifies
[Metrics Server](installation/03-backup.md#verify-and-publish-backup-infrastructure)
using the local CA bundle. The operator verified CPU and memory usage for
`backup-cp1` in Headlamp.

## Shared infrastructure

Trust and Backup share the [UPS and shutdown coordinator](inventory.md#shared-infrastructure). It hosts Trust's [bootstrap KMS](security/security.md#trust-bootstrap-kms).

## Pi

Three control-plane nodes and two workers, with a separate cold spare. Each active node has an OS mirror and a Piraeus data SSD; see [disk allocation](inventory.md#ssd-allocation).

### Central monitoring

[Pi][pi-work] will host the shared `kube-prometheus-stack` (Prometheus, Grafana, and Alertmanager) across its three control-plane nodes, with Telegram notifications. Persistent monitoring data will use Piraeus volumes replicated across control-plane nodes. Pi is intended to stay on, so monitoring can remain available while Backup is offline.

[Loki deployment][pi-work] is TBD. If added, it will run on Pi as part of the central monitoring stack.

Trust and Backup will scrape metrics locally with lightweight collectors and send them to Pi using Prometheus remote write once the stack is running. Track the rollout in the [Pi worklog][pi-work].

## Metal

Three control-plane nodes and four workers, with a separate M920x cold spare. Piraeus uses the single-disk or mirrored `piraeus` pools in [inventory.md](inventory.md#metal). The [other ZFS pools](../.worklog/todo/3-deferred/design-metal-manual-storage.md) and the `ethereum` XFS filesystem remain outside automated preparation under the [storage ownership rules](layout.md#provisioning-and-storage-ownership).

### Dedicated storage network

Metal's 2.5 Gbit/s interfaces carry Piraeus/DRBD data only; management and ordinary application traffic use other interfaces. The tentative topology uses one switch for control-plane nodes and one for workers, with a possible inter-switch link. Switch hardware is listed in [inventory.md](inventory.md#dedicated-storage-network); [cabling, addressing, subnets, routing and MTU][metal-work] remain TBD.

## Workload and Piraeus placement

Selected infrastructure workloads, including monitoring, may run on control-plane nodes; application workloads belong on workers where workers exist. Scheduling must reserve control-plane capacity and keep general applications off those nodes. [Talos settings, labels, taints, tolerations and reservations](../.worklog/todo/2-nice-to-have/settle-deployment-conventions.md) remain TBD; single-node clusters need a policy suited to their purpose.

The [Piraeus design](../.worklog/todo/1-planned/design-piraeus-storage.md) proposes one data plane per cluster for Pi and Metal, spanning control-plane and worker nodes, with no cross-cluster replication.

| Proposed StorageClass | Diskful replica preference |
| --- | --- |
| `piraeus-infrastructure` | Control-plane nodes. |
| `piraeus-workloads` | Worker nodes. |

Names are provisional. The likely default is **Placement Count 2**: two diskful replicas per volume. Diskless quorum participants/tiebreakers may cross role boundaries and do not add data copies. Replica placement and workload scheduling are separate policies.

The [storage worklog](../.worklog/todo/1-planned/design-piraeus-storage.md) covers pool preparation, LINSTOR properties, preferred versus strict placement, fallback, quorum and the [encryption path](security/security.md#disk-encryption-and-opentofu). Validate maintenance and loss of a node, switch, or inter-switch link before adoption; two replicas alone do not establish availability guarantees.

[Piraeus replicated volumes](https://piraeus.io/docs/stable/tutorial/replicated-volumes/) documents Placement Count.

## UPS coordination

The [UPS shutdown plan](../.worklog/todo/1-planned/design-ups-shutdown.md) covers all three coordinators. The coordinators and UPS assignments are listed in [inventory.md](inventory.md#shared-infrastructure), [Pi](inventory.md#pi), and [Metal](inventory.md#ups-and-shutdown-coordination). They are supporting hosts, separate from Talos nodes; management and power-return policy belong in [layout.md](layout.md#ups-shutdown-coordinators).

[pi-work]: ../.worklog/todo/1-planned/prepare-pi-bootstrap.md
[metal-work]: ../.worklog/todo/3-deferred/prepare-metal-bootstrap.md
