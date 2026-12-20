# Installation

Main TODO list for installing the homelab and implementing its helpers and repository layout. Work through one step at a time, expanding the runbook and code as each installation is tried for real.

## Main TODO list

| Step | Runbook | Implementation | Real-install verification |
| --- | --- | --- | --- |
| [00 - YubiKey setup](00-yubikey-setup.md) | Verified procedure | Offline setup helpers, shared wrapping library/CLI and external virtualenv | PASS 2026-11-04: all four tokens, cross-token/software unwrap and independent replica retrieval |
| [01 - Main coordinator](01-main-coordinator.md) | [Startup](01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener) and [installation](01-main-coordinator.md#stage-the-locked-service) | `ups-aux` runs Trust's bootstrap KMS. Scheduled renewal and reload remain open. | Verified base setup, hardening, production TLS, live node authorization, lock and expiry. |
| [02 - Trust](02-trust.md) | [Talos rebuild](02-trust.md#trust-pi-rebuild-checklist), [infrastructure](02-trust.md#deploy-trust-infrastructure) and [workloads](trust-openbao.md) | Encrypted Talos, Kubernetes, ZFS LocalPV, cert-manager, MetalLB and Metrics Server installed. [OpenBao](trust-openbao.md) initialized and unsealed. Encrypted state published for both roots. | All 25 checks passed. Verified encrypted boot, [rebuild with the original ZFS mirror](02-trust.md#reuse-the-encrypted-trust-data-mirror), retained LocalPV, staging DNS-01 and [OpenBao DNS and HTTPS](trust-openbao-network.md) from the workstation. Pi and Metal client checks remain deferred. |
| [03 - Backup](03-backup.md) | [Talos installation](03-backup.md#review-and-validate-the-config) and [existing mirror recovery](03-backup.md#reuse-the-existing-backup-data-mirror) | Encrypted Talos, Kubernetes, [Backup infrastructure](03-backup.md#deploy-backup-infrastructure), Garage and Headlamp installed. Encrypted state published for both roots. | All 34 checks passed. Verified automatic pool unlock, Garage persistence and signed HTTPS transfers, Headlamp viewer access and node metrics. OS reinstall with the existing mirror remains untested. |

Keep detailed TODOs and verification results in the owning runbook. Update this table as work progresses; written instructions or configuration alone do not establish a verified installation.

Later milestones; split and number their runbooks when the next step is concrete:

- [x] [Boot the first Backup Talos node](03-backup.md#first-encrypted-boot) through the Trust-hosted KMS adapter. Verified 2026-11-28.
- [x] Verify [Trust certificate publication to OpenBao](trust-cert-manager.md#cross-cluster-certificate-delivery) through External Secrets Operator, including an update after reissuance.
- [x] [Reinstall Trust and restore production OpenBao](02-trust.md#clean-reinstall-and-openbao-recovery) from a scheduled R2 backup. Production restore verified 2026-12-08. A one-off backup and isolated restore passed on 2026-12-11.
- [x] Verify [Backup KMS unlock after Trust recovery](03-backup.md#verify-backup-kms-after-trust-recovery). Verified 2026-12-11.
- [x] [Bootstrap Backup Kubernetes](03-backup.md#bootstrap-kubernetes). Cluster health verified 2026-12-11.
- [x] [Commission new Backup storage](03-backup.md#commission-new-backup-storage) and [verify automatic unlock](03-backup.md#verify-the-backup-data-mirror-after-reboot). Verified 2026-12-13.
- [x] [Deploy Backup infrastructure](03-backup.md#deploy-backup-infrastructure). All 17 checks passed on 2026-12-20, including local Metrics Server certificate issuance and the absence of ACME issuers.
- [x] [Prepare Backup workloads](03-backup.md#prepare-the-backup-workload-root). Verified DNS, both Trust certificate publishers, reader grants and Garage secrets.
- [x] [Deploy Garage and Headlamp](03-backup.md#deploy-backup-workloads). [Verified persistence, signed S3 transfers, HTTPS and viewer login](03-backup.md#backup-workload-results) on 2026-12-19. Node metrics and all 17 workload checks passed on 2026-12-20.
- [ ] [Verify backup clients and restores](../backup-and-restore.md#other-backup-coverage) with representative workload data as clients come online.
- [ ] Install Pi, its coordinator, and home automation workloads.
- [ ] Deploy [central monitoring on Pi](../clusters.md#central-monitoring), then install lightweight collectors on Trust and Backup and verify that Pi receives metrics from both.
- [ ] Install Metal, its coordinator, and heavier workloads.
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
