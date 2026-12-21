# Design encrypted manual storage integration for Metal

## Next step

Map the [Metal workers' existing ZFS pools](../../../docs/inventory.md#workers)
to disks, datasets, encryption roots and consumers. Verify the current
encryption status before planning migration. Keep [Piraeus](../1-planned/design-piraeus-storage.md)
and worker3's `ethereum` XFS filesystem outside this work.

## Expected follow-ups

- [ ] Plan manual migration where needed, including a verified backup,
      recovery path and explicit disk assignments. Preserve the
      [manual storage boundary](../../../docs/layout.md#provisioning-and-storage-ownership).
- [ ] Define [key custody and recovery](../../../docs/security/security.md#disk-encryption-and-opentofu),
      import, unlock, mounting and workload access. Keep consumers stopped
      when a required pool, key or mount is missing.
- [ ] Rehearse on disposable storage. Check encryption inheritance, data
      integrity, reboot behavior and independent key recovery. Document
      the procedure and read-only checks for [Metal rollout](prepare-metal-bootstrap.md).
