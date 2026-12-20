# Clusters

Trust and Backup run Kubernetes on Talos Linux. Pi and Metal are planned for Talos Linux.

See the [network overview](network.md) for VLANs, IP allocations, and the CNI and load balancer plan. See [inventory.md](inventory.md) for hardware and disk assignments, [layout.md](layout.md) for tool scopes and provisioning, and [security.md](security/security.md) for secret handling and encryption.

Each cluster will run its own Headlamp instance for Kubernetes visibility and management.

Each cluster will use local cert-manager for internal service certificates.
[Trust](installation/trust-headlamp.md#cpu-and-memory-metrics) and
[Backup](installation/03-backup.md#verify-and-publish-backup-infrastructure) use it
to issue TLS certificates for Metrics Server.
Trust remains the only Kubernetes cluster with Cloudflare credentials and
ACME issuers for [publicly trusted certificates](#certificate-factory).

## Trust

Independent, single-node foundation. All other clusters depend on its services. The intended Talos node policy allows workloads on the control-plane node, `trust-cp1`. Bootstrap, disk unlock, and OpenBao recovery use independently available credentials. Workloads that start after OpenBao can use its [workload secret delivery](installation/trust-workload-secrets.md).

| Function | Components |
| --- | --- |
| Ingress | Traefik. Trust's [MetalLB Layer 2 configuration](installation/trust-metallb.md) covers `10.10.0.200`–`10.10.0.209`. The [OpenBao workload](installation/trust-openbao.md) requests `10.10.0.200` for its HTTPS Service. The [HTTPS listener](installation/trust-openbao-network.md) passed the client test from the operator workstation. Pi and Metal client checks are deferred until their VLANs are set up. |
| Storage | Local persistent volumes via ZFS LocalPV on the [Trust data mirror](inventory.md#trust), separate from the OS mirror. |
| Observability | Metrics will go to [Pi's monitoring stack](#central-monitoring). |
| Secrets | OpenBao for application/service secrets and Transit-backed disk-key wrapping through the deployed Backup Talos KMS adapter. |
| Image registry | [Zot](installation/trust-zot.md) is deployed on Trust's encrypted ZFS data mirror and serves the ARM64 KMS adapter. |
| Certificates | [cert-manager with Let's Encrypt and Cloudflare DNS-01](installation/trust-cert-manager.md) is installed in Trust infrastructure, with both issuers ready and staging DNS-01 issuance verified. The [certificate factory](#certificate-factory) published the production Garage certificate to OpenBao. |

Trust Kubernetes hosts the [Backup Talos KMS adapter](installation/trust-talos-kms.md).
Separate [adapters](security/security.md#talos-kms-adapter) for Pi and Metal
will use the same OpenBao Transit backend for system-volume unlock. Trust
uses its independent
[YubiKey-backed KMS](security/security.md#trust-bootstrap-kms) on `ups-aux`.

Trust's OS and data mirrors are planned. The [inventory](inventory.md#mirror-assignments)
records the selected SSDs and their ATA device links.

OpenBao storage, backups, and recovery are specified in [backup-and-restore.md](backup-and-restore.md#openbao-online-backups).

### Certificate factory

Trust is the central DNS-01 certificate issuer for the homelab. Trust
[verified production publication](installation/trust-cert-manager.md#first-production-publication)
for `s3.k8s-aux.simlun.se` on 2026-12-13. Each cross-cluster certificate
has one [OpenBao declaration](installation/trust-cert-manager.md#publish-the-garage-certificate)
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
continues to use its independent [Certbot flow](installation/trust-kms-cloudflare.md).

The Garage publisher has its own role scoped to `workload-kv/backup/garage/tls`.
Trust verified the [Backup reader role](installation/trust-workload-secrets.md#backup-eso-reader-access)
and its read-only policy for this entry. [ESO is ready on Backup](installation/03-backup.md#plan-and-apply-backup-infrastructure).
Backup's [reader and TLS sync](installation/03-backup.md#publisher-and-reader-verification)
passed the initial smoke checks. The leaf certificate fingerprints matched
on Trust, Backup and Traefik. See the [delivery checks](installation/03-backup.md#troubleshoot-workload-delivery)
to troubleshoot certificate delivery.

## Backup

Single-node cluster on the [Lenovo ThinkCentre M93p Tiny](inventory.md#backup). Its installed RAID1 OS mirror passed the [encrypted boot check after Trust recovery](installation/03-backup.md#verify-backup-kms-after-trust-recovery). [Kubernetes bootstrap and readiness](installation/03-backup.md#bootstrap-kubernetes) passed on 2026-12-11. The [encrypted `backup-data` ZFS mirror](installation/03-backup.md#verify-the-backup-data-mirror-after-reboot) imported and unlocked automatically after reboot on 2026-12-13. [ZFS LocalPV](installation/03-backup.md#plan-and-apply-backup-infrastructure) is ready on `backup-data`. Smoke checks confirmed the `Retain` policy and volume expansion setting on `backup-zfs-retain`.

[Garage v2.4.1](installation/03-backup.md#deploy-backup-workloads) runs
as one replica. Its [retained volumes](installation/03-backup.md#garage-storage-design)
hold metadata (`64Gi`) and object data (`5Ti`) on the encrypted mirror.
[Internal S3 verification](installation/03-backup.md#garage-deployment-and-persistence-results)
on TCP 3900 confirmed that the node identity and object survived pod replacement.
RPC and administration use pod loopback. Backup's [Garage server reader](installation/03-backup.md#provision-garage-server-secrets)
synced the RPC secret and administration token into separate Kubernetes
Secrets. The TLS reader keeps its certificate-only grant.

The [Traefik listener](installation/03-backup.md#plan-and-apply-backup-infrastructure)
at `10.10.0.210:443` terminates TLS using the certificate from Trust's
[certificate factory](#certificate-factory). The Garage Ingress routes
`s3.k8s-aux.simlun.se` to S3 only. The operator workstation
[verified signed transfers over HTTPS](installation/03-backup.md#garage-https-results).
[Backup clients and retention schedules](backup-and-restore.md#other-backup-coverage) remain TBD.

[Backup Headlamp](installation/03-backup.md#backup-headlamp-results) shares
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

Pi will host the shared `kube-prometheus-stack` (Prometheus, Grafana, and Alertmanager) across its three control-plane nodes, with Telegram notifications. Persistent monitoring data will use Piraeus volumes replicated across control-plane nodes. Pi is intended to stay on, so monitoring can remain available while Backup is offline.

Loki deployment is TBD. If added, it will run on Pi as part of the central monitoring stack.

Trust and Backup will scrape metrics locally with lightweight collectors and send them to Pi using Prometheus remote write once the stack is running. Track the rollout in the [installation TODO list](installation/README.md#main-todo-list).

## Metal

Three control-plane nodes and four workers, with a separate M920x cold spare. Piraeus uses the single-disk or mirrored `piraeus` pools in [inventory.md](inventory.md#metal). Other ZFS pools and the `ethereum` XFS filesystem remain outside automated preparation under the [storage ownership rules](layout.md#provisioning-and-storage-ownership).

### Dedicated storage network

Metal's 2.5 Gbit/s interfaces carry Piraeus/DRBD data only; management and ordinary application traffic use other interfaces. The tentative topology uses one switch for control-plane nodes and one for workers, with a possible inter-switch link. Switch hardware is listed in [inventory.md](inventory.md#dedicated-storage-network); cabling, addressing, subnets, routing, and MTU remain TBD.

## Workload and Piraeus placement

Selected infrastructure workloads, including monitoring, may run on control-plane nodes; application workloads belong on workers where workers exist. Scheduling must reserve control-plane capacity and keep general applications off those nodes. Talos settings, labels, taints, tolerations, and reservations remain TBD; single-node clusters need a policy suited to their purpose.

Pi and Metal each propose one Piraeus data plane spanning control-plane and worker nodes, with no cross-cluster replication.

| Proposed StorageClass | Diskful replica preference |
| --- | --- |
| `piraeus-infrastructure` | Control-plane nodes. |
| `piraeus-workloads` | Worker nodes. |

Names are provisional. The likely default is **Placement Count 2**: two diskful replicas per volume. Diskless quorum participants/tiebreakers may cross role boundaries and do not add data copies. Replica placement and workload scheduling are separate policies.

Pool preparation, LINSTOR properties, preference versus strict constraints, fallback, quorum, and the [encryption path](security/security.md#disk-encryption-and-opentofu) remain TBD. Validate maintenance and loss of a node, switch, or inter-switch link before adoption; two replicas alone do not establish availability guarantees.

[Piraeus replicated volumes](https://piraeus.io/docs/stable/tutorial/replicated-volumes/) documents Placement Count.

## UPS coordination

The coordinators and UPS assignments are listed in [inventory.md](inventory.md#shared-infrastructure), [Pi](inventory.md#pi), and [Metal](inventory.md#ups-and-shutdown-coordination). They are supporting hosts, separate from Talos nodes; management and power-return policy belong in [layout.md](layout.md#ups-shutdown-coordinators).
