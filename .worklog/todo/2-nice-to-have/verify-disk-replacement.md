# Document and verify disk replacement on Trust and Backup

## Next step

Compare [Trust's OS replacement procedure](../../../runbooks/trust-recovery.md#replace-an-os-raid1-member)
with [Backup's SATA and USB disks](../../../docs/inventory.md#disk-identities).
Identify platform-specific boot checks and safe test hardware for a
single failed member. Keep independent recovery copies available.

## Expected follow-ups

- [ ] Document and test degraded boot, MD RAID1 rebuild, boot from the
      replacement alone and encrypted unlock on both platforms.
- [ ] Write a shared manual procedure for replacing one failed member of
      `trust-data` or `backup-data`. Verify stable identities, capacity and
      the surviving member before replacement. Respect the
      [manual repair boundary](../../../docs/layout.md#provisioning-and-storage-ownership).
- [ ] Verify resilver completion, mirror health, encryption, dataset
      bindings and fixture integrity after reboot. Run smoke checks and
      review repeat plans. Update the inventory and affected runbooks.
