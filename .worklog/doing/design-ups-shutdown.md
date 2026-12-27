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
- The operator confirmed all three hosts use the GS308E and chose to skip
  the preliminary route and TCP checks. Verify gateway-independent shutdown
  access during the later rehearsal.

## Local monitoring

[PR #104](https://github.com/simlun-ai/homelab/pull/104) adds the
[monitoring role](../../support/ups/ansible/roles/coordinator_nut/).
The Debian 13 packages reviewed were `2.8.1-5+deb13u1`.
[NUT lists the Eaton 3S family](https://github.com/networkupstools/nut/blob/v2.8.1/data/driver.list.in#L308)
and [matches the USB ID](https://github.com/networkupstools/nut/blob/v2.8.1/drivers/mge-hid.c#L42-L69).
The exact fields available on the 850 require a live reading.

### Offline verification

- The Debian driver enumerator recognized `aux` in the rendered configuration.
  A dry run of `upsdrvctl` selected `usbhid-ups`. Debian's `upsd` and `upsc`
  exchanged simulated readings through the configured loopback listener
  with `dummy-ups`. The production check rejects that driver.
- A local rehearsal of the verification play with disposable files and
  simulated system and USB responses reported zero changes. This did not
  test service startup or the physical UPS on the Pi.
- `CI_MOCK_SWAP=1 make ci` passed, including Ansible syntax and lint,
  host selection, shutdown safeguards and telemetry failure cases.

## Next step

With operator approval, [install local monitoring](../../runbooks/ups-monitoring.md)
on `ups-aux` and record the driver version, model, line status and available
measurements. Check a repeat application for zero changes. Keep mains power
connected and leave shutdown automation disabled.

## Plan

- [x] Confirm the battery-backed equipment and USB detection on `ups-aux`.
- [x] Review the NUT packages and implement local monitoring and verification.
- [ ] Deploy monitoring to `ups-aux` and verify live data and shutdown safeguards.
- [ ] Measure how long both nodes and the coordinator need to halt.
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
- [ ] Implement the shutdown service and a Prometheus exporter in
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
