# Network overview

The UniFi Cloud Gateway Ultra provides the three VLANs, DHCP, inter-VLAN routing, and firewall enforcement. Netgear managed switches carry the VLANs using 802.1Q tagging. Each VLAN uses `10.<VLAN_ID>.0.0/24` with a gateway at `.1`.

## VLANs and DHCP

| VLAN | UniFi network | DNS domain | Subnet | Gateway | DHCP start | DHCP end | Purpose |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | `k8s-aux` | `k8s-aux.lundmark.internal` | `10.10.0.0/24` | `10.10.0.1` | `10.10.0.241` | `10.10.0.254` | Trust (OpenBao), Backup (Garage), and their shared UPS coordinator |
| 11 | `k8s-pi` | `k8s-pi.lundmark.internal` | `10.11.0.0/24` | `10.11.0.1` | `10.11.0.241` | `10.11.0.254` | Pi cluster |
| 12 | `k8s-metal` | `k8s-metal.lundmark.internal` | `10.12.0.0/24` | `10.12.0.1` | `10.12.0.241` | `10.12.0.254` | Metal cluster |

In UniFi, use subnet mask `255.255.255.0` on all three networks. Each DHCP pool has 14 addresses.

## Address allocation

The last octet has the same meaning on all three VLANs.

| Last octet | Allocation |
| --- | --- |
| `.0` | Network address |
| `.1` | UniFi gateway |
| `.2`–`.9` | Infrastructure |
| `.10`–`.19` | Talos control plane |
| `.20`–`.29` | Talos workers |
| `.30`–`.191` | Reserved |
| `.192` | Load balancer block start, unused |
| `.193`–`.222` | Load balancers |
| `.223` | Load balancer block end, unused |
| `.224`–`.239` | Reserved |
| `.240` | DHCP block start, unused |
| `.241`–`.254` | DHCP clients |
| `.255` | Broadcast |

`10.<VLAN_ID>.0.192/27` and `10.<VLAN_ID>.0.240/28` are logical reservations for load balancers and DHCP. Each VLAN is routed as a single `/24`, and hosts use that prefix length. Match load balancer traffic with one `/27` per VLAN in UniFi firewall rules. Scope access to sensitive endpoints such as OpenBao more narrowly.

### Confirmed static addresses

| Host | Address |
| --- | --- |
| `ups-aux.k8s-aux.lundmark.internal` (`ups-aux`, Raspberry Pi 3) | `10.10.0.5` |
| `trust-cp1.k8s-aux.lundmark.internal` (Trust Talos node) | `10.10.0.10` |
| Backup Talos node | `10.10.0.15` |

Node and coordinator addresses are still open for [Pi and `ups-pi`][pi-work] and [Metal and `ups-metal`][metal-work].

## Required DNS entries

| Type | DNS name | Value | Purpose | Status |
| --- | --- | --- | --- | --- |
| A | `trust-api.k8s-aux.lundmark.internal` | `10.10.0.10` | Trust Kubernetes API | Configured; resolution verified 2026-11-08 |
| A | `ups-aux.k8s-aux.lundmark.internal` | `10.10.0.5` | Coordinator SSH and Ansible | UniFi device **Local DNS Record** enabled. Ansible connected using the name on 2026-11-09. |
| A | `kms.k8s-aux.simlun.se` | `10.10.0.5` | Trust coordinator KMS TLS endpoint | UniFi resolver `10.10.0.1` returned `10.10.0.5` from `simlun-x1`; the Pi also resolved the name during its static network rehearsal (2026-11-09) |
| A | `kms-backup.k8s-aux.simlun.se` | `10.10.0.202` | Backup KMS adapter on Trust | [Encrypted boot verified](installation/03-backup.md#first-encrypted-boot) on 2026-11-28. |
| A | `bao.k8s-aux.simlun.se` | `10.10.0.200` | Trust OpenBao HTTPS endpoint using Let's Encrypt DNS-01 | Configured in UniFi. Resolver `10.10.0.1` and workstation `simlun-x1` returned `10.10.0.200`, and HTTPS returned HTTP 200 on 2026-11-21. |
| A | `headlamp-trust.k8s-aux.simlun.se` | `10.10.0.203` | Trust Headlamp HTTPS endpoint using Let's Encrypt DNS-01 | Local UniFi record resolved to `10.10.0.203` and HTTPS returned HTTP 200 from `simlun-x1` on 2026-11-28. |
| A | `registry.k8s-aux.simlun.se` | `10.10.0.201` | Trust Zot HTTPS endpoint using Let's Encrypt DNS-01 | Verified from the operator workstation on 2026-11-22. |
| A | `s3.k8s-aux.simlun.se` | `10.10.0.210` | Garage S3 HTTPS via Traefik on Backup | UniFi resolver `10.10.0.1` and the operator workstation returned `10.10.0.210`. The workstation [verified TLS and signed S3 transfers](../runbooks/backup.md#verify-garage-https) on 2026-12-19. |
| A | `garage.k8s-aux.simlun.se` | `10.10.0.210` | Garage administration via shared Traefik | [UniFi and workstation DNS, trusted LAN access and untrusted network denial verified on 2026-12-22](../.worklog/done/0020-garage-web-ui.md#live-ui-rollout-on-2026-12-22). |
| A | `headlamp-backup.k8s-aux.simlun.se` | `10.10.0.210` | Backup Headlamp HTTPS via Traefik | UniFi and workstation DNS resolved to `10.10.0.210` on 2026-12-19. [HTTPS returned HTTP 200 and the served certificate matched the synchronized Secret](../runbooks/certificate-delivery.md#verify-both-https-certificates). |

### Configure on the UniFi gateway

For the `ups-aux` SSH hostname, open the `ups-aux` device in UniFi Network,
enable **Local DNS Record**, and set it to `ups-aux.k8s-aux.lundmark.internal`.
The operator verified this method on 2026-11-09.

For a DNS policy, use **Settings → Policy Table → Create New Policy → DNS**.
This path was verified on the Cloud Gateway Ultra on 2026-11-08. Select
**Host (A)**, enter the DNS name and address from the table, then click **Add**.
Enter the hostname alone, without `https://` or a port.

### Verify resolution

The operator verified both the gateway directly and the normal workstation
resolver from `simlun-x1` on 2026-11-08:

```sh
dig @10.10.0.1 trust-api.k8s-aux.lundmark.internal +short
getent ahostsv4 trust-api.k8s-aux.lundmark.internal
```

Both resolved to `10.10.0.10`. Clients must use the gateway's DNS service,
directly or through a resolver forwarding this domain to it.

## OpenBao client access

Add the A record above and permit TCP 443 from the [Pi][pi-work] and [Metal][metal-work] cluster
clients and their UPS coordinators. Scope the UniFi rules to the OpenBao
MetalLB address `10.10.0.200` and place them ahead of the inter-VLAN deny policy.

| Source | Destination | Access |
| --- | --- | --- |
| Pi cluster and `ups-pi` on VLAN 11 (`10.11.0.0/24`) | `10.10.0.200` on VLAN 10 | TCP 443 |
| Metal cluster and `ups-metal` on VLAN 12 (`10.12.0.0/24`) | `10.10.0.200` on VLAN 10 | TCP 443 |
| Backup and `ups-aux` on VLAN 10 (`10.10.0.0/24`) | `10.10.0.200` on VLAN 10 | Same VLAN. Verify local access. |

Resolve `bao.k8s-aux.simlun.se` from each client network and verify HTTPS
with normal certificate validation. Let's Encrypt verifies the public
DNS-01 TXT record. The OpenBao HTTPS listener uses private addressing.

## Kubernetes API endpoint

Trust's client URL is `https://trust-api.k8s-aux.lundmark.internal:6443`.
The required DNS entry above points directly to the single control-plane node;
no API load balancer is introduced. Talos administration continues to target
the explicit node address independently of this Kubernetes DNS name.
DNS verification does not establish that the Kubernetes API is running.

## Kubernetes networking

All four clusters are independent, including Trust and Backup on VLAN 10. The [architecture review](../.worklog/todo/2-nice-to-have/reconcile-architecture-docs.md) covers the configured Trust and Backup networks. The [Pi][pi-work] and [Metal][metal-work] networks are planned. The proposed pod and service CIDRs are disjoint from each other and from all three VLANs.

| [Cluster](clusters.md) | VLAN | Talos topology | CNI | Load balancer | Proposed pod CIDR | Proposed service CIDR |
| --- | --- | --- | --- | --- | --- | --- |
| Trust | 10 | Single node | Flannel | MetalLB L2 | `10.128.0.0/16` | `10.240.0.0/16` |
| Backup | 10 | Single node | Flannel | MetalLB L2 | `10.129.0.0/16` | `10.241.0.0/16` |
| Pi | 11 | Multiple nodes | Cilium | Cilium | `10.130.0.0/16` | `10.242.0.0/16` |
| Metal | 12 | Multiple nodes | Cilium | Cilium | `10.131.0.0/16` | `10.243.0.0/16` |

On the shared VLAN, reserve `10.10.0.200`–`10.10.0.209` for Trust and `10.10.0.210`–`10.10.0.219` for Backup. [Trust](../runbooks/trust-openbao-network.md#metallb-and-dns) uses `trust-services` and [Backup](installation/03-backup.md#plan-and-apply-backup-infrastructure) uses `backup-services`. Both pools cover their respective reserved ranges with automatic allocation disabled. OpenBao uses `10.10.0.200`. Zot and the Backup KMS adapter are configured to request `10.10.0.201` and `10.10.0.202`, respectively. The separate [Metal storage network](clusters.md#dedicated-storage-network) has its own [addressing plan to settle][metal-work].

## Gateway and UPS outages

Trust and Backup share a UPS. The [shutdown plan](../.worklog/todo/1-planned/design-ups-shutdown.md) calls for `ups-aux` to run `talosctl` against their static node addresses. This path can work during a gateway outage while the switch path remains powered and VLAN 10 stays intact. Inter-VLAN traffic requires the gateway. The [Trust cold-start procedure](security/security.md#trust-bootstrap-kms) still depends on working DNS and public NTP.

Temporary OpenBao and Garage outages are acceptable. Running clusters can continue using Kubernetes Secrets already synchronized by External Secrets Operator while OpenBao is unavailable. New and refreshed values require OpenBao to be reachable. Garage is intended for periodic backups, with schedules and retention covered by the [backup design](backup-and-restore.md).

## Trust KMS endpoint readiness

The [coordinator KMS](installation/01-main-coordinator.md) serves gRPC over
TLS at `https://kms.k8s-aux.simlun.se` (`10.10.0.5:443`). It uses
[Cloudflare DNS-01](../runbooks/trust-kms-cloudflare.md) for a public
certificate without exposing the listener to the Internet. The
[Trust installer](../clusters/trust/talos/trust-cp1-zfs.schematic.yaml)
supplies the static address, DNS and NTP before Talos opens `STATE`.
The Pi verified this path on an encrypted cold boot. Gateway rules alone
cannot isolate VLAN 10 peers. See [KMS admission](security/trust-bootstrap-kms.md#proposed-readiness-tls-and-admission-behavior).

Trust Kubernetes hosts [Backup's KMS adapter](../runbooks/talos-kms-adapter.md)
at `kms-backup.k8s-aux.simlun.se` (`10.10.0.202:443`). Its
[client authorization policy](security/security.md#talos-kms-adapter)
relies on trusted access to VLAN 10 and preservation of Backup's boot
source IP (`10.10.0.15`). The same policy applies to the planned
[Pi][pi-work] and [Metal][metal-work] adapters. Routing from VLANs 11
and 12 must preserve each node's boot source IP. Endpoint names and
addresses for those adapters remain pending.

### Trust KMS listener admission

The implemented TLS authorization slice binds only `10.10.0.5:443`, after explicit
production identity recovery. `ups-aux`'s host firewall allows TCP 443 from
`trust-cp1` (`10.10.0.10/32`) and the existing management networks (currently
`192.168.254.0/24`). Loopback remains allowed. The temporary Pi maintenance DHCP
address is excluded. Other coordinators do not receive this rule. The operator verified the deployed
listener from the workstation on 2026-11-11. The Pi also reached TCP 443 from `10.10.0.10` in maintenance try mode and
returned to DHCP after rollback. Source-IP admission is containment within
the approved trusted-network model, not node authentication. See the
[listener validation steps](../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener).

[pi-work]: ../.worklog/todo/1-planned/prepare-pi-bootstrap.md
[metal-work]: ../.worklog/todo/3-deferred/prepare-metal-bootstrap.md
