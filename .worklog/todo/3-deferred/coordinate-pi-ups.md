# Plan and implement UPS coordination on `ups-pi`

## Next step

After [Pi bootstrap](../1-planned/prepare-pi-bootstrap.md) verifies the
coordinator base, confirm the Eaton 3S850 USB connection, protected loads
and local network path. Use the [Trust and Backup implementation plan](../../doing/design-ups-shutdown.md)
as the starting point for Pi's shutdown triggers and sequence.

## Expected follow-ups

- Plan scoped shutdown credentials and access to Pi nodes during a gateway
  outage. Account for workloads, replicated storage and loss of monitoring.
- Adapt the shared NUT, shutdown service and exporter roles. Test outage
  scenarios offline, deploy to `ups-pi` and add read-only checks.
- Once [central monitoring](../../../docs/clusters.md#central-monitoring)
  is available, connect and verify the `ups-aux` and `ups-pi` exporters.
- Extend the shared shutdown and [startup](../../../runbooks/startup.md)
  procedures. Rehearse power loss, power return and manual recovery with
  Trust available before Pi. Verify workloads and scheduled jobs resume.
  Record stay-off settings, limitations and manual isolation needs for
  Pi boards, the coordinator and UPS outlets in the inventory.

## Sources

- [Pi inventory](../../../docs/inventory.md#pi)
- [UPS coordinator layout and power policy](../../../docs/layout.md#ups-shutdown-coordinators)
- [Coordinator base setup](../../../runbooks/ups-coordinator-base-setup.md)
- [Gateway and UPS outages](../../../docs/network.md#gateway-and-ups-outages)
