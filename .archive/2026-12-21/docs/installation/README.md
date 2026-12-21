# Installation milestones

Archived on 2026-12-21 from the [installation index at `9608ede`](https://github.com/simlun-ai/homelab/blob/9608edeb74911860b197541fb3ba92aec0c0baba/docs/installation/README.md).
See the [current index](../../../../docs/installation/README.md) for installation order and remaining work.

## Installation status

| Step | Runbook | Implementation | Real-install verification |
| --- | --- | --- | --- |
| [00 - YubiKey setup](../../../../docs/installation/00-yubikey-setup.md) | Verified procedure | Offline setup helpers, shared wrapping library/CLI and external virtualenv | PASS 2026-11-04: all four tokens, cross-token/software unwrap and independent replica retrieval |
| [01 - Main coordinator](../../../../docs/installation/01-main-coordinator.md) | [Startup](../../../../docs/installation/01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener) and [installation](../../../../docs/installation/01-main-coordinator.md#stage-the-locked-service) | `ups-aux` runs Trust's bootstrap KMS. Scheduled renewal and reload remain open. | Verified base setup, hardening, production TLS, live node authorization, lock and expiry. |
| [02 - Trust](../../../../docs/installation/02-trust.md) | [Talos rebuild](../../../../docs/installation/02-trust.md#trust-pi-rebuild-checklist), [infrastructure](../../../../docs/installation/02-trust.md#deploy-trust-infrastructure) and [workloads](../../../../docs/installation/trust-openbao.md) | Encrypted Talos, Kubernetes, ZFS LocalPV, cert-manager, MetalLB and Metrics Server installed. [OpenBao](../../../../docs/installation/trust-openbao.md) initialized and unsealed. Encrypted state published for both roots. | All 25 checks passed. Verified encrypted boot, [rebuild with the original ZFS mirror](../../../../docs/installation/02-trust.md#reuse-the-encrypted-trust-data-mirror), retained LocalPV, staging DNS-01 and [OpenBao DNS and HTTPS](../../../../docs/installation/trust-openbao-network.md) from the workstation. Pi and Metal client checks remain deferred. |
| [03 - Backup](../../../../docs/installation/03-backup.md) | [Talos installation](../../../../docs/installation/03-backup.md#review-and-validate-the-config) and [existing mirror recovery](../../../../docs/installation/03-backup.md#reuse-the-existing-backup-data-mirror) | Encrypted Talos, Kubernetes, [Backup infrastructure](../../../../docs/installation/03-backup.md#deploy-backup-infrastructure), Garage and Headlamp installed. Encrypted state published for both roots. | All 34 checks passed. Verified automatic pool unlock, Garage persistence and signed HTTPS transfers, Headlamp viewer access and node metrics. OS reinstall with the existing mirror remains untested. |

## Completed milestones

- [x] [Boot the first Backup Talos node](../../../../docs/installation/03-backup.md#first-encrypted-boot) through the Trust-hosted KMS adapter. Verified 2026-11-28.
- [x] Verify [Trust certificate publication to OpenBao](../../../../docs/installation/trust-cert-manager.md#cross-cluster-certificate-delivery) through External Secrets Operator, including an update after reissuance.
- [x] [Reinstall Trust and restore production OpenBao](../../../../docs/installation/02-trust.md#clean-reinstall-and-openbao-recovery) from a scheduled R2 backup. Production restore verified 2026-12-08. A one-off backup and isolated restore passed on 2026-12-11.
- [x] Verify [Backup KMS unlock after Trust recovery](../../../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery). Verified 2026-12-11.
- [x] [Bootstrap Backup Kubernetes](../../../../docs/installation/03-backup.md#bootstrap-kubernetes). Cluster health verified 2026-12-11.
- [x] [Commission new Backup storage](../../../../docs/installation/03-backup.md#commission-new-backup-storage) and [verify automatic unlock](../../../../docs/installation/03-backup.md#verify-the-backup-data-mirror-after-reboot). Verified 2026-12-13.
- [x] [Deploy Backup infrastructure](../../../../docs/installation/03-backup.md#deploy-backup-infrastructure). All 17 checks passed on 2026-12-20, including local Metrics Server certificate issuance and the absence of ACME issuers.
- [x] [Prepare Backup workloads](../../../../docs/installation/03-backup.md#prepare-the-backup-workload-root). Verified DNS, both Trust certificate publishers, reader grants and Garage secrets.
- [x] [Deploy Garage and Headlamp](../../../../docs/installation/03-backup.md#deploy-backup-workloads). [Verified persistence, signed S3 transfers, HTTPS and viewer login](../../../../docs/installation/03-backup.md#backup-workload-results) on 2026-12-19. Node metrics and all 17 workload checks passed on 2026-12-20.
