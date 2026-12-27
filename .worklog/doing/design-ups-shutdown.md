# Plan and implement UPS coordination on `ups-aux`

## Goal

Shut down Backup before Trust on loss of mains power to their
[shared Eaton 3S850](../../docs/inventory.md#shared-infrastructure).
Keep shutdown local to VLAN 10 and recovery manual. The
[coordinator base](../../runbooks/ups-coordinator-base-setup.md) and
[Trust bootstrap KMS](../../docs/security/security.md#trust-bootstrap-kms)
are in place. UPS monitoring and automatic shutdown are not deployed.

## Confirmed setup

- The operator confirmed the [battery-backed loads](../../docs/inventory.md#shared-infrastructure),
  including the Netgear GS308E switch. The gateway is on separate power.
- On `ups-aux`, Debian 13.7 reported USB ID `0463:ffff` as `MGE UPS Systems UPS`
  with the `usbhid` driver and one HID device, `/dev/hidraw0`. The inspection
  found no installed NUT packages or systemd units.

## Next step

From `ups-aux`, check the routes and TCP connectivity to the Talos API at
both [static node addresses](../../docs/network.md#confirmed-static-addresses).
Leave the gateway online. This read-only check establishes a baseline.
Access during a gateway outage still needs a separate test.

## Plan

- [x] Confirm the battery-backed equipment and USB detection on `ups-aux`.
- [ ] Check local connectivity to both nodes. Identify the signals available
      to NUT and measure how long both nodes and the coordinator need to halt.
- [ ] Define shutdown thresholds, time limits and handling for lost telemetry,
      unreachable nodes and mains returning before or after shutdown starts.
- [ ] Design [scoped service credentials](../../secrets/yubikey.md#bootstrap-coverage-still-to-resolve)
      separate from administrator access. Verify local `talosctl` access to
      both static node addresses with the [gateway unavailable](../../docs/network.md#gateway-and-ups-outages)
      and the Trust KMS locked.
- [ ] Write and rehearse `runbooks/shutdown.md` for planned shutdown. Stop
      writes and scheduled jobs, halt Backup then Trust, and confirm hosts
      have halted before removing power. Link it from the
      [runbook index](../../runbooks/README.md) and [startup procedure](../../runbooks/startup.md).
- [ ] Implement NUT, the shutdown service and a Prometheus exporter in
      [shared Ansible roles](../../docs/layout.md#ups-shutdown-coordinators).
      Scope deployment to `ups-aux`, review firewall access and preserve
      existing KMS and certificate renewal behavior.
- [ ] Test simulated outage and recovery sequences offline. Add read-only
      checks, document rollout and rollback, then deploy to `ups-aux` and
      verify monitoring and local metrics before enabling automatic shutdown.
- [ ] Rehearse power loss and return with the operator. Check the
      [stay-off policy](../../docs/layout.md#power-loss-shutdown-and-manual-startup)
      for both nodes, the coordinator and UPS outlets. Record settings,
      hardware limitations and any manual isolation in the inventory.
- [ ] Rehearse [manual Trust-first startup](../../runbooks/startup.md),
      verify services and scheduled jobs resume, and record results and
      handoff notes here.

[Pi](../todo/3-deferred/coordinate-pi-ups.md) owns central collection of
`ups-aux` metrics once monitoring is available.
[Metal](../todo/3-deferred/coordinate-metal-ups.md) owns its three-UPS design.
