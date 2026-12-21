# Design encrypted Piraeus storage

## Next step

Resolve the shared storage and placement decisions for Pi and Metal. Specify
which disks Piraeus may prepare, where encryption applies, how control-plane
and worker replica preferences work, and what quorum and fallback behavior
are acceptable. Use each cluster's inventory and network constraints.

## Expected follow-ups

- Implement and validate pool preparation and StorageClasses after the
  [Pi](prepare-pi-bootstrap.md) and [Metal](../3-deferred/prepare-metal-bootstrap.md)
  clusters are ready. Keep workloads assigned to the intended node roles.
- Exercise maintenance and loss of a node, switch, or inter-switch link on
  the relevant cluster. Record actual storage behavior and smoke checks
  before using the design for production workloads.

## Sources

- [Workload and Piraeus placement](../../../docs/clusters.md#workload-and-piraeus-placement)
- [Disk encryption policy](../../../docs/security/security.md#disk-encryption-and-opentofu)
- [Provisioning and storage ownership](../../../docs/layout.md#provisioning-and-storage-ownership)
