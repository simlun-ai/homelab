# Operator runbooks

For a new system, follow the [installation order](../docs/installation/README.md).
On an existing system, recover the original keys, state and storage before
making changes. Exit an expired admin shell and use separate terminals for
Trust and Backup.

## Start here

| System | Operate | Recover |
| --- | --- | --- |
| YubiKeys | [Use a key](../secrets/yubikey.md) | [Offline setup failures](yubikey-setup.md) |
| UPS coordinators | [Check hardening](ups-coordinator-base-setup.md) · [SSH agent](coordinator-ssh-key.md) · [Console password](coordinator-passwords.md) | [Replace a card](ups-coordinator-base-setup.md#image-a-new-or-replacement-card) |
| Main coordinator | [Check KMS and authorize TLS](main-coordinator.md) | [Certificate and DNS](trust-kms-cloudflare.md) · [Service recovery](main-coordinator.md#replace-a-card-or-update-the-service) |
| Trust | [Admin shell, boot and smoke tests](trust.md) | [Pi, disks and keys](trust-recovery.md) · [Production OpenBao restore](trust-openbao-restore.md) |
| Backup | [Admin shell, smoke tests and applications](backup.md) | [KMS, OS reinstall and Garage bindings](backup-recovery.md) |

## Maintain the clusters

- [Upgrade Talos](talos-upgrade.md), or reconcile the installed configuration
  on [Trust](trust.md#reconcile-the-running-talos-configuration)
  or [Backup](backup.md#reconcile-the-running-talos-configuration).
- Manage [Trust infrastructure](trust-opentofu-bootstrap.md) and
  [workloads](trust-openbao.md). Check [MetalLB](trust-metallb.md),
  [cert-manager](trust-cert-manager.md), [Headlamp](trust-headlamp.md)
  or [Zot](trust-zot.md).
- [Unseal OpenBao](trust-openbao-initialize.md#unseal-and-verify),
  [verify HTTPS or sign in](trust-openbao-network.md),
  [check backups and isolated restores](trust-openbao-backup-operations.md),
  [review grants and rotate secrets](trust-workload-secrets.md)
  or [verify the Backup KMS adapter](trust-talos-kms.md).
- [Check Garage and Headlamp](backup.md#verify-applications),
  [grow Garage storage](backup.md#growing-garage-storage) or
  [troubleshoot a Backup deployment](backup.md#troubleshoot-deployments).
