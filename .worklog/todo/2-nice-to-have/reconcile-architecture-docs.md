# Reconcile architecture documentation with deployed infrastructure

## Next step

Compare the [cluster overview](../../../docs/clusters.md#trust),
[network plan](../../../docs/network.md#kubernetes-networking) and
[catalog](../../../docs/components.md) with the committed configuration and
operator verification records. Separate deployed, configured and planned
components. Leave genuinely unknown versions explicit.

## Expected follow-ups

- [ ] Clarify Trust's direct MetalLB Services and Backup's Traefik ingress.
      Check both clusters' CNI, load balancer pools and pod and service
      CIDRs against their Talos and OpenTofu configuration.
- [ ] Reconcile the [KMS implementation checklist](../../../docs/security/helper-implementation.md#remaining-implementation-work)
      with the deployed daemon. Decide whether [coordinator-local copies](../../../docs/security/encrypted-record-storage.md#coordinator-deployment)
      of wrapped DNS and node records are still intended under workstation
      authorization.
- [ ] Replace the obsolete rationale for deferring [wrapped-record backups](../../../docs/backup-and-restore.md#wrapped-record-backups).
      Link to [backup planning](../1-planned/plan-other-backup-coverage.md) and state
      which recovery copies have actually been verified.
- [ ] Check related runbooks, links and version references together.
      Preserve historical records and leave deployment changes separate.
