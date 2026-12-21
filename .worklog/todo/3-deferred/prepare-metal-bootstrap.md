# Prepare Metal cluster bootstrap

## Next step

Confirm the active Metal nodes and their disk and NIC assignments. Settle the
management and early-boot network inputs for the first Talos node and
`ups-metal`. Keep the dedicated storage network design separate from the
management path.

## Expected follow-ups

- Bring up `ups-metal`, deploy Metal's scoped Trust-hosted KMS adapter, and
  verify the first encrypted boot before expanding enrollment. Check OpenBao
  access from the Metal VLAN.
- Resolve the dedicated storage switch topology, cabling, addressing, and
  MTU. Validate Metal's failure cases when adopting the [shared Piraeus
  design](../1-planned/design-piraeus-storage.md).
- Add Headlamp, heavier workloads, and service smoke checks as they come
  online. Preserve existing manual ZFS pools and the `ethereum` XFS
  filesystem during automated provisioning.

## Sources

- [Installation order](../../../docs/installation/README.md)
- [Metal inventory](../../../docs/inventory.md#metal)
- [Metal storage network](../../../docs/clusters.md#dedicated-storage-network)
- [Network assignments](../../../docs/network.md)
- [Storage ownership](../../../docs/layout.md#provisioning-and-storage-ownership)
