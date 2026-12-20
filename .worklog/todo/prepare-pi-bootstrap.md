# Prepare Pi cluster bootstrap

## Next step

Confirm the Pi node inventory, assigned disks, early-boot addresses, and
`ups-pi` address. Define the first node's Talos boot and KMS prerequisites
using the existing Backup adapter deployment as the reference.

## Expected follow-ups

- Bring up `ups-pi`, deploy Pi's scoped Trust-hosted KMS adapter, and verify
  the first encrypted boot. Expand to the remaining nodes, then verify access
  to Trust's OpenBao from the Pi VLAN.
- Validate and deploy Pi's Piraeus storage after the [shared storage
  design](design-piraeus-storage.md) is settled. Install home automation
  workloads, Headlamp, and the smoke tests for the services actually deployed.
- [Garage on Backup](../done/0006-set-up-backup-and-garage.md) passed tests
  with disposable data. Coordinate [client checks and restore tests](plan-other-backup-coverage.md)
  with real workload data before relying on backups of persistent Pi workloads.
- Deploy central monitoring with replicated storage and notifications. Then
  add Trust and Backup collectors and prove that Pi receives their metrics.
  Revisit Loki once the monitoring stack is running.

## Sources

- [Installation roadmap](../../docs/installation/README.md#main-todo-list)
- [Pi inventory](../../docs/inventory.md#pi)
- [Network assignments](../../docs/network.md)
- [Trust-hosted KMS adapter rollout](../../docs/installation/trust-talos-kms.md)
- [Central monitoring](../../docs/clusters.md#central-monitoring)
