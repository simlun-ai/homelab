# Operator runbooks

[Choose which live system tests to run](live-tests.md).

[Start the homelab after a complete shutdown](startup.md).

For a new system, follow the [installation order](../docs/installation/README.md).
On an existing system, recover the original keys, state and storage before
making changes. Exit an expired admin shell and use separate terminals for
Trust and Backup.

## Start here

| System | Operate | Recover |
| --- | --- | --- |
| YubiKeys | [Use a key](../secrets/yubikey.md) | [Offline setup failures](yubikey-setup.md) |
| UPS coordinators | [Check hardening](ups-coordinator-base-setup.md) · [SSH agent](coordinator-ssh-key.md) · [Console password](coordinator-passwords.md) | [Replace a card](ups-coordinator-base-setup.md#image-a-new-or-replacement-card) |
| Main coordinator | [Check KMS and authorize TLS](main-coordinator.md) · [Monitor the UPS](ups-monitoring.md) | [Certificate and DNS](trust-kms-cloudflare.md) · [Service recovery](main-coordinator.md#replace-a-card-or-update-the-service) |
| Trust | [Admin shell, boot and smoke tests](trust.md) | [Pi, disks and keys](trust-recovery.md) · [Production OpenBao restore](trust-openbao-restore.md) |
| Backup | [Admin shell, smoke tests and applications](backup.md) | [KMS, OS reinstall and Garage bindings](backup-recovery.md) |

## Shared procedures

- [Review OpenTofu plans, publish state or recover a failed apply](opentofu.md).
- [Sign in to Headlamp and check metrics](headlamp.md).
- [Review grants, check secrets or rotate credentials](workload-secrets.md).
- [Check TLS certificate lifetimes and renewal dates](cert-ttl.md).
- [Trace certificate delivery from Trust to Backup](certificate-delivery.md).
- [Operate the Talos KMS adapter on Trust and verify Backup unlock](talos-kms-adapter.md).
- [Upgrade Talos](talos-upgrade.md) or reconcile the installed configuration
  on [Trust](trust.md#reconcile-the-running-talos-configuration)
  or [Backup](backup.md#reconcile-the-running-talos-configuration).

## Trust services

- [Review workload changes](trust-workloads.md), [check ACME issuance](trust-cert-manager.md)
  or [publish to Zot](trust-zot.md).
- [Unseal OpenBao](trust-openbao-initialize.md#unseal-and-verify),
  [check MetalLB, DNS and HTTPS or sign in](trust-openbao-network.md)
  or [verify backups and isolated restores](trust-openbao-backup-operations.md).

## Backup services

- [Deploy Garage](../docs/installation/03-backup.md#deploy-backup-workloads),
  [review an upgrade](backup.md#review-a-garage-upgrade),
  [check Garage](backup.md#verify-applications),
  [verify Garage administration](backup.md#verify-garage-administration),
  [test signed S3 transfers](backup.md#verify-garage-https),
  [grow storage](backup.md#growing-garage-storage) or
  [troubleshoot a deployment](backup.md#troubleshoot-deployments).
