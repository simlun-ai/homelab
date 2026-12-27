# Monitor the shared UPS on ups-aux

Run from the homelab root on the management workstation with the
[coordinator tools](ups-coordinator-base-setup.md#workstation-setup),
trusted SSH host key and [loaded administrator key](coordinator-ssh-key.md#load-before-management-operations).
Ansible uses passwordless sudo. No cluster session or KMS boot window is needed.

This setup reads the [shared UPS](../docs/inventory.md#shared-infrastructure)
over USB. **It provides no automatic shutdown protection.** Leave mains
power connected. No firewall changes, exporter or Talos credentials are involved.

## Install or update

Use a hardened 64-bit Debian 13 coordinator with `lsusb` and `pgrep`.
Connect only one UPS matching the [inventory](../support/ups/inventory.yaml).
The role owns `nut.conf`, `ups.conf`, `upsd.conf`, `upsd.users` and
`upsmon.conf` under `/etc/nut`. Stop if another installation owns these files.

```zsh
make -C support/ups nut-install HOST=ups-aux
```

This installs Debian's NUT packages, refreshes USB permissions and starts
the USB HID driver and local data server. Configuration changes restart
NUT. The play runs the checks below before returning.

The role masks `nut-monitor.service` to prevent `upsmon` from starting.
A [dpkg permission override](https://manpages.debian.org/trixie/dpkg/dpkg-statoverride.1.en.html)
keeps the separate `nutshutdown` hook non-executable across upgrades.
Leave both safeguards in place.

## Verify monitoring

After reboot, package updates or USB changes, run this read-only check.

```zsh
make -C support/ups verify-nut HOST=ups-aux
```

Expect zero changes. The check compares the installed files with the role,
checks both shutdown safeguards, verifies the driver and server, and requires
`upsd` to listen only on `127.0.0.1:3493`. It reads `aux` with
[`upsc`](https://manpages.debian.org/trixie/nut-client/upsc.8.en.html)
and retries briefly while the driver connects.

Expect `usbhid-ups` and `OL` on mains. `OB` means the UPS reports battery
operation. If unexpected, check mains power before continuing. Review the
reported model, load and battery charge in percent, runtime in seconds
and low thresholds. Missing optional fields appear as `not reported`.
Do not infer runtime from an absent or untested reading.

## Troubleshooting

If the check fails, stop and inspect the failing task. Check the USB data
cable and device ID for missing or stale data. For service errors, inspect
`nut-driver@aux.service` and `nut-server.service` in the coordinator journal.
Resolve the cause and repeat the check. Never test monitoring by issuing
power commands or disconnecting mains.
