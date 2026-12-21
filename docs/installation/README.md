# Installation

Trust needs the main coordinator to unlock its system disks.
Backup needs [Trust's KMS adapter](trust-talos-kms.md).

**Reinstalling?** Start with [Trust recovery](../../runbooks/trust-openbao-restore.md#prepare-independent-recovery)
or [Backup recovery](03-backup.md). Preserve the original keys, state and data mirrors.

## Installation order

Step 00 runs offline. Before step 01, complete [workstation setup](../../README.md#workstation-setup)
once for the coordinator, Trust and Backup.

| Step | Procedures | Verified on hardware |
| --- | --- | --- |
| [00 YubiKeys](00-yubikey-setup.md) | [Offline setup](00-yubikey-setup.md#1-enter-the-offline-workspace-and-prepare-tools) · [Verify the set](00-yubikey-setup.md#4-verify-the-complete-set-and-stored-entry) | All four tokens and independent replica retrieval passed. |
| [01 Main coordinator](01-main-coordinator.md) | [Base setup](../../runbooks/ups-coordinator-base-setup.md) · [Install KMS](01-main-coordinator.md#stage-the-locked-service) · [Startup](01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener) | `ups-aux` passed hardening, TLS, boot authorization, lock and expiry checks. |
| [02 Trust](02-trust.md) | [Talos and ZFS](02-trust.md#trust-pi-rebuild-checklist) · [Infrastructure](../../runbooks/trust-opentofu-bootstrap.md) · [Workloads](trust-openbao.md) | OpenBao restored from R2. [25/25 smoke checks](02-trust.md#smoke-test-the-running-installation) passed. |
| [03 Backup](03-backup.md) | [Talos and ZFS](03-backup.md#review-and-validate-the-config) · [Infrastructure](03-backup.md#deploy-backup-infrastructure) · [Workloads](03-backup.md#prepare-the-backup-workload-root) | Garage and Headlamp deployed. [34/34 smoke checks](03-backup.md#smoke-test-the-running-installation) passed. |

The smoke results are from 2026-12-20. All four OpenTofu plans showed
no changes. Both clusters were installed incrementally. A fresh install
with one apply per root remains untested.

## Main TODO list

### Installed systems

- [ ] Match the [scheduled OpenBao backup and restore receipts](trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
  and test [offline recovery](trust-openbao-backups.md#offline-copy-of-r2).
- [ ] Test independent coordinator startup and
  [automate KMS certificate renewal and reload](01-main-coordinator.md#additional-kms-setup--todo).
- [ ] Verify [Trust Headlamp certificate renewal](trust-headlamp.md#certificate-renewal).
- [ ] Verify a Backup OS reinstall with the [existing mirror](03-backup.md#reuse-the-existing-backup-data-mirror)
  and [retained Garage volumes](03-backup.md#recover-garage-bindings).
- [ ] Implement and test [UPS shutdown and manual startup](../layout.md#power-loss-shutdown-and-manual-startup).

### Pi and Metal

For each cluster, set up its [coordinator](../../runbooks/ups-coordinator-base-setup.md)
and [KMS adapter on Trust](trust-talos-kms.md) before the first encrypted boot.
Verify [OpenBao access](trust-openbao-network.md#verify-https-and-publish-state)
from its VLAN and validate [encrypted Piraeus storage](../clusters.md#workload-and-piraeus-placement)
before deploying persistent workloads.

- [ ] Install [Pi](../clusters.md#pi), Headlamp and home automation workloads.
- [ ] Deploy [central monitoring on Pi](../clusters.md#central-monitoring).
  Add collectors on Trust and Backup and verify Pi receives metrics from both.
- [ ] Install [Metal](../clusters.md#metal), Headlamp and heavier workloads.
- [ ] [Test backup clients and restores](../backup-and-restore.md#other-backup-coverage)
  with representative data as workloads come online.
