# Settle deployment conventions for the remaining clusters

## Next step

Review the open repository layout decisions against the working Trust
example. Settle which cluster facts belong in machine-readable node and
disk declarations, how they stay aligned with the inventory, and where
Helm, OpenTofu, and scripts own changes. Decide how repository-owned
charts are published as immutable artifacts.

## Expected follow-ups

- Apply the agreed conventions as Backup, Pi, and Metal acquire their own
  workloads. Establish state ownership, encrypted state and recovery inputs,
  scoped tools, and deployment checks in each scope as it needs them.
- Verify the ARM64 operator toolchain on hardware when that workstation
  path is needed.
- Use the working Trust entry points to distinguish conventions that need
  new tooling from older draft layout proposals.

## Sources

- [Open layout decisions](../../docs/layout.md#open-decisions)
- [Shared implementation and chart publishing](../../docs/layout.md#shared-implementation)
- [Trust OpenTofu workflow](../../runbooks/trust-opentofu-bootstrap.md)
- [Talos tool rehearsal](../../docs/experiments/trust/bootstrap-notes.md#scoped-tooling-and-native-validation-point-4)
- [Unresolved state credential coverage](../../docs/security/yubikey.md#bootstrap-coverage-still-to-resolve)
