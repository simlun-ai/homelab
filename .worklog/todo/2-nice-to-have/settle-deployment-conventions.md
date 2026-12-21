# Settle deployment conventions for the remaining clusters

## Next step

Review the open repository layout decisions against Trust and Backup.
Settle which cluster facts belong in machine-readable node and
disk declarations, how they stay aligned with the inventory, and where
Helm, OpenTofu, and scripts own changes. Decide how repository-owned
charts are published as immutable artifacts.

## Expected follow-ups

- Define [workload scheduling](../../../docs/clusters.md#workload-and-piraeus-placement)
  separately from Piraeus replica placement. Set control-plane reservations,
  labels, taints and tolerations for Pi and Metal. Document single-node
  exceptions for Trust and Backup. Verify actual placement after rollout.
- Apply the agreed conventions as Pi and Metal acquire their own
  workloads. Establish state ownership, encrypted state and recovery inputs,
  scoped tools, and deployment checks in each scope as it needs them.
- Verify the ARM64 operator toolchain on hardware when that workstation
  path is needed.
- Use the working Trust entry points to distinguish conventions that need
  new tooling from older draft layout proposals.

## Sources

- [Open layout decisions](../../../docs/layout.md#open-decisions)
- [Shared implementation and chart publishing](../../../docs/layout.md#shared-implementation)
- [OpenTofu workflow](../../../runbooks/opentofu.md)
- [Trust tooling and validation](../../../clusters/trust/README.md#scoped-tools-and-validation)
- [Unresolved state credential coverage](../../../secrets/yubikey.md#bootstrap-coverage-still-to-resolve)
