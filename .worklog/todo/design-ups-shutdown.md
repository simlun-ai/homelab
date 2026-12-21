# Design UPS shutdown and manual startup

## Next step

Map the UPS monitoring connections, shutdown triggers, and sequencing. Use
`ups-aux` as the first verified coordinator base and resolve how Metal's
three UPS units are monitored. Include the scoped service credentials and
local shutdown access needed when the gateway is unavailable.

## Expected follow-ups

- Add NUT, the shutdown service, and a Prometheus exporter to the shared
  coordinator setup. Roll them out to the other coordinators after their
  base systems are verified.
- Verify shutdown on power loss and return, device-specific stay-off
  behavior, and the [manual Trust-first startup sequence](../../runbooks/startup.md). Record hardware
  limitations and power settings in the inventory.
- Connect exporter metrics once Pi's monitoring stack is available.

## Sources

- [UPS coordinator layout and power policy](../../docs/layout.md#ups-shutdown-coordinators)
- [Coordinator base setup](../../runbooks/ups-coordinator-base-setup.md)
- [Gateway and UPS outages](../../docs/network.md#gateway-and-ups-outages)
- [UPS service credential coverage](../../secrets/yubikey.md#bootstrap-coverage-still-to-resolve)
