"""Read-only coordinator checks. Run as root so ss can identify every upsd socket."""

import subprocess
import sys
from pathlib import Path

LISTENER = "127.0.0.1:3493"
MEASUREMENTS = (
    "driver.name",
    "driver.version",
    "ups.model",
    "ups.status",
    "ups.load",
    "battery.charge",
    "battery.charge.low",
    "battery.runtime",
    "battery.runtime.low",
)


def output(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, text=True, timeout=5)
    if result.returncode:
        raise SystemExit(f"{' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def check_shutdown_disabled(hook: Path) -> None:
    unit = "nut-monitor.service"
    if output("systemctl", "show", "-p", "UnitFileState", "--value", unit) != "masked":
        raise SystemExit("nut-monitor must be persistently masked")
    if output("systemctl", "show", "-p", "ActiveState", "--value", unit) != "inactive":
        raise SystemExit("nut-monitor must be inactive")
    if subprocess.run(["pgrep", "-x", "upsmon"], timeout=5).returncode != 1:
        raise SystemExit("Cannot confirm that upsmon is stopped")
    override = output("dpkg-statoverride", "--list", str(hook))
    if override != f"root root 644 {hook}" or hook.stat().st_mode & 0o111:
        raise SystemExit("NUT system shutdown hook must stay non-executable")


def check_listener(sockets: str) -> None:
    listeners = [line.split()[3] for line in sockets.splitlines() if '"upsd",' in line]
    if listeners != [LISTENER]:
        raise SystemExit(f"Expected upsd only on {LISTENER}, found {listeners}")


def report(data: str) -> None:
    values = dict(line.split(": ", 1) for line in data.splitlines() if ": " in line)
    if values.get("driver.name") != "usbhid-ups":
        raise SystemExit("Expected the USB HID driver")
    if values.get("driver.flag.allow_killpower", "0") != "0":
        raise SystemExit("Unexpected driver permission to cut power")
    status = set(values.get("ups.status", "").split())
    if len(status & {"OL", "OB"}) != 1 or status & {"FSD", "OFF", "WAIT"}:
        raise SystemExit(
            f"Unexpected UPS status: {values.get('ups.status', 'missing')}"
        )
    for key in MEASUREMENTS:
        print(f"{key}: {values.get(key, 'not reported')}")


def verify(device: str, hook: Path) -> None:
    check_shutdown_disabled(hook)
    for unit in ("nut.target", f"nut-driver@{device}.service", "nut-server.service"):
        output("systemctl", "is-enabled", "--quiet", unit)
        output("systemctl", "is-active", "--quiet", unit)
    check_listener(output("ss", "-H", "-ltnp"))
    report(output("upsc", f"{device}@{LISTENER}"))


if __name__ == "__main__":
    try:
        verify(sys.argv[1], Path(sys.argv[2]))
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SystemExit(str(error)) from error
