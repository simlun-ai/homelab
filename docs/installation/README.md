# Installation

Main TODO list for installing the homelab and implementing its helpers and repository layout. Work through one step at a time, expanding the runbook and code as each installation is tried for real.

## Main TODO list

| Step | Runbook | Implementation | Real-install verification |
| --- | --- | --- | --- |
| [00 - YubiKey setup](00-yubikey-setup.md) | Verified procedure | Offline setup helpers, shared wrapping library/CLI and external virtualenv | PASS 2026-11-04: all four tokens, cross-token/software unwrap and independent replica retrieval |
| [01 - Main coordinator](01-main-coordinator.md) | Shared base setup linked; additional KMS TODO | Base inventory, scoped tools, bootstrap/hardening/verification, wrapped administrator password and shared SSH key workflows; KMS TODO | `ups-aux` base setup verified on 2026-11-06. Locked production TLS verified on 2026-11-11; live-node authorization pending. |
| [02 - Trust](02-trust.md) | Encrypted Talos/Kubernetes install and rebuild runbook | Encrypted Talos, Kubernetes, ZFS LocalPV, [cert-manager](trust-cert-manager.md), and [MetalLB](trust-metallb.md) installed. [OpenBao workload](trust-openbao.md) initialized and unsealed. The [HTTPS listener](trust-openbao-network.md) is active. | Encrypted boot, Kubernetes, retained LocalPV, and staging DNS-01 issuance verified. OpenBao local DNS and HTTPS verified from the operator workstation. Pi and Metal client checks are deferred. Encrypted state published for both roots. |
| [03 - Backup](03-backup.md) | Backup and Garage installation complete | Encrypted Talos, Kubernetes, ZFS LocalPV, Garage, Headlamp, cert-manager and Metrics Server installed. | All 34 smoke checks passed. Verified Garage persistence and signed HTTPS transfers with disposable data, Headlamp viewer access and node metrics. Encrypted state published for both roots. |

Keep detailed TODOs and verification results in the owning runbook. Update this table as work progresses; written instructions or configuration alone do not establish a verified installation.

Later milestones; split and number their runbooks when the next step is concrete:

- [x] [Boot the first Backup Talos node](03-backup.md#first-encrypted-boot) through the Trust-hosted KMS adapter. Verified 2026-11-28.
- [x] Verify [Trust certificate publication to OpenBao](trust-cert-manager.md#cross-cluster-certificate-delivery) through External Secrets Operator, including an update after reissuance.
- [x] [Reinstall Trust and restore production OpenBao](02-trust.md#clean-reinstall-and-openbao-recovery) from a scheduled R2 backup. Production restore verified 2026-12-08. The [one-off backup and isolated restore](../experiments/trust/openbao-restore.md#6-verify-backups-after-the-rebuild) completed verification on 2026-12-11.
- [x] Verify [Backup KMS unlock after Trust recovery](03-backup.md#verify-backup-kms-after-trust-recovery). Verified 2026-12-11.
- [x] [Bootstrap Backup Kubernetes](03-backup.md#bootstrap-kubernetes). Cluster health verified 2026-12-11.
- [x] [Commission Backup storage](03-backup.md#create-the-encrypted-backup-data-mirror) and [verify internal Garage S3 persistence](03-backup.md#garage-deployment-and-persistence-results) across pod replacement. Verified 2026-12-19.
- [x] [Expose Garage through Traefik](03-backup.md#garage-https-results). Verified the served certificate and signed single-part and multipart transfers from the operator workstation on 2026-12-19.
- [ ] [Verify backup clients and restores](../backup-and-restore.md#other-backup-coverage) with representative workload data as clients come online.
- [ ] Install Pi, its coordinator, and home automation workloads.
- [ ] Deploy [central monitoring on Pi](../clusters.md#central-monitoring), then install lightweight collectors on Trust and Backup and verify that Pi receives metrics from both.
- [ ] Install Metal, its coordinator, and heavier workloads.
- [x] [Prepare Backup Headlamp TLS and reader access](03-backup.md#prepare-backup-headlamp-tls). Verified DNS, TCP 443, publication and reader readiness on 2026-12-19.
- [x] [Deploy Headlamp on Backup](03-backup.md#backup-headlamp-results). Verified HTTPS and viewer login on 2026-12-19.
- [x] [Install Backup cert-manager](03-backup.md#install-and-verify-backup-cert-manager) for internal service certificates and verify the split from Trust's ACME issuers.
- [x] [Deploy Metrics Server on Backup](03-backup.md#backup-metrics-server-results). Verified node CPU and memory usage in Headlamp on 2026-12-20.
- [ ] Deploy Headlamp on Pi and Metal as each cluster comes online.

## Working method

1. Settle the next step's blocking TBDs and write its prerequisites, ordered commands, expected results, and recovery actions. Identify the host where each command runs.
2. Implement the required helpers, configuration, pinned tooling, and Make entry points alongside the instructions.
3. Try the step on the actual hardware and correct the code and runbook from the results.
4. Record the tested repository revision, relevant tools/hardware, outcome, and remaining problems without secret output. Mark verification complete only after the required checks pass.
5. Continue with the next sensible step, adding `NN-<headline>.md` runbooks as needed.

## Incremental repository layout

Create each part when a runbook first needs it, following [layout.md](../layout.md):

| Path | First use |
| --- | --- |
| `scripts/homelab/`, `requirements.txt`, `python.mk` | [Workstation Python](../../README.md#workstation-python) for shared administration helpers. |
| `support/hsm/` | System prerequisites and optional Trust KMS probes and rehearsals. Step 00 uses the standalone homelab-hsm CLI. |
| `support/ups/` | Coordinator configuration, Ansible, services, and scoped tooling. |
| `secrets/manifest.json` | Public credential catalogue. |
| `secrets/wrapped/` | Private `homelab-secrets` submodule containing authenticated encrypted records only. |
| `tools/homelab-hsm/` | Separate code submodule containing the shared `homelab_secrets/` Python project, CLI, dependencies, and tests. |
| `clusters/trust/`, `make/` | Trust configuration, version pins, and shared Make implementation. |

Installation runbooks own executable procedures, with shared coordinator OS/Ansible setup in [the reusable base runbook](../../runbooks/ups-coordinator-base-setup.md). Keep architecture, security policy, and backup design in their [existing owning documents](../layout.md#document-ownership), linking to them here. Keep related documentation synchronized as decisions and verified behavior change.
