# Plan and implement UPS coordination on `ups-metal`

## Next step

Map how `ups-metal` will monitor [all three UPS units](../../../docs/inventory.md#ups-and-shutdown-coordination).
UPS 1 powers the coordinator, switches and control plane. Determine what
can still be reached and halted when any one unit loses power or telemetry,
and when multiple units run on battery together.

## Expected follow-ups

- Define triggers, time limits and shutdown order for each failure case.
  Plan scoped credentials and local access during a gateway outage.
- After [Metal bootstrap](prepare-metal-bootstrap.md) verifies the
  coordinator base, adapt the [shared coordinator roles](../../doing/design-ups-shutdown.md)
  for NUT, shutdown and metrics. Test the failure cases offline, deploy
  to `ups-metal`, add read-only checks and verify exporter collection
  with [central monitoring](../../../docs/clusters.md#central-monitoring).
- Extend the shared shutdown and [startup](../../../runbooks/startup.md)
  procedures. Rehearse power loss, power return and manual recovery with
  Trust available before Metal. Verify workloads and scheduled jobs resume.
  Record stay-off settings, limitations and manual isolation needs for
  nodes, the coordinator and UPS outlets in the inventory.

## Sources

- [UPS coordinator layout and power policy](../../../docs/layout.md#ups-shutdown-coordinators)
- [Coordinator base setup](../../../runbooks/ups-coordinator-base-setup.md)
- [Gateway and UPS outages](../../../docs/network.md#gateway-and-ups-outages)
