# Review Talos KMS adapter client authorization

## Next step

Review the [Trust-hosted adapter](../../../runbooks/talos-kms-adapter.md#prepare-the-image-and-backup-registration)
that unlocks Backup. It checks the source IP and registered hardware UUID.
Document what those checks establish and what the network must enforce.
The [coordinator work](finish-trust-coordinator-authorization.md) covers
Trust's own boot path separately.

## Expected follow-ups

- [ ] Evaluate client authentication available to stock Talos before
      `STATE` opens. Review source IP preservation, VLAN isolation and
      the [scoped Transit grants](../../../docs/security/security.md#talos-kms-adapter)
      for Backup and future Pi and Metal clients.
- [ ] Record the selected controls and residual risks. Implement approved
      changes and test rejection of unregistered or mismatched clients
      and requests when OpenBao is unavailable.
- [ ] Verify Backup unlock on a controlled cold boot, run both smoke
      suites and check repeat plans. Update the network and security
      documents and the adapter runbook.
