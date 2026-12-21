# UPS coordinator base setup

`ups-aux` passed bootstrap, hardening and local console login on 2026-11-06.
The operator repeated all seven hardening checks with zero changes on
2026-12-20. Installation on `ups-pi` and `ups-metal` remains unverified.

Run from the homelab root on the management workstation unless marked
**Pi console**. Select one [coordinator](../support/ups/inventory.yaml)
at a time. Replace both the Make selector and SSH name in the examples.
For a new Pi, start with [workstation setup](#workstation-setup).

| Make selector | SSH name for `administrator` | Network |
| --- | --- | --- |
| `HOST=ups-aux` | `ups-aux.k8s-aux.lundmark.internal` | Trust/Backup, VLAN 10, static `10.10.0.5` |
| `HOST=ups-pi` | `ups-pi` | Pi, VLAN 11, DHCP reservation during setup |
| `HOST=ups-metal` | `ups-metal` | Metal, VLAN 12, DHCP reservation during setup |

## Check or update an installed coordinator

Use the [workstation tools](#workstation-setup). If the agent lacks the
[shared SSH key](coordinator-ssh-key.md#load-before-management-operations),
run `make -C support/ups ssh-key-load`. The key expires after one hour.

Use this read-only check to confirm the installed configuration.

```zsh
make -C support/ups verify-hardening HOST=ups-aux
```

Expect zero changes and no failures. This covers SSH, Python, the
`administrator` account, 64-bit OS, passwordless sudo, firewall,
security updates and active memory protections.

For a configuration update, preview both plays on the provisioned host.

```zsh
make -C support/ups diff HOST=ups-aux
```

Review the Ansible check-mode output. Stop if nothing needs changing or
if the changes are unexpected. Apply intended changes with
[bootstrap and hardening](#bootstrap-and-hardening).
For a Trust KMS restart, use [step 01](../docs/installation/01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener).

## Workstation setup

Use Ubuntu 22.04+ with Git, [pyenv and its build dependencies](https://github.com/pyenv/pyenv/wiki#suggested-build-environment)
and a [verified YubiKey](../docs/installation/00-yubikey-setup.md).
Run once in a pyenv-enabled shell with network access independent of the
clusters. Only the package installer uses sudo.

```zsh
bash support/ups/install-system-dependencies.sh &&
  pyenv install -s "$(cat .python-version)" &&
  git submodule update --init -- tools/homelab-hsm secrets/wrapped &&
  make python-tools &&
  make -C support/ups -j1 tools inventory syntax
```

The [repository pin](../.python-version) selects Python 3.13.18. Both
environments support Python 3.13–3.14.
Ansible uses `support/ups/.venv`. Token helpers use the [shared environment](../README.md#workstation-python).
Confirm local OTP access and [workstation memory protections](../docs/security/security.md#secret-handling-boundary)
before handling credentials.

## Image a new or replacement card

**Writing erases the selected device.** Before replacing a working card,
preserve recovery access and the [coordinator records](../docs/security/encrypted-record-storage.md#coordinator-deployment).
On `ups-aux`, account for the [local Certbot state](../docs/installation/trust-kms-cloudflare.md#replace-a-lost-production-identity)
and schedule the outage outside Trust boots. Reuse the shared SSH identity
and the selected Pi's wrapped password.

Compare this output before and after inserting the microSD card.

```zsh
lsblk -o NAME,PATH,SIZE,MODEL,SERIAL,TRAN,MOUNTPOINTS
```

In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), keep
system-drive exclusion on. Select **Raspberry Pi 3**, **Raspberry Pi OS
Lite (64-bit)** and the verified card. Record the image release and use
the same release for all three.

- Set the short hostname, user `administrator`, timezone and keyboard layout.
- Enable **public-key-only SSH** with `support/ups/coordinator_ed25519.pub`.
  Leave Wi-Fi and Raspberry Pi Connect unconfigured.
- If required, [set an initial console password](coordinator-passwords.md#use-during-installation-or-recovery).
  Keep credentials out of saved presets. Never copy a private key to the card.
- Review, write, verify and eject.

## First boot and trusted SSH access

**Pi console** — Insert the card, connect wired Ethernet to the assigned
VLAN and power on from the UPS-backed adapter. Match the wired MAC from
`ip link show` to the UniFi DHCP lease and [inventory](../docs/inventory.md#shared-infrastructure).
For `ups-pi` and `ups-metal`, reserve the lease and configure name
resolution for the short hostname. Their final addresses remain TBD.

**Only on `ups-aux`** — Note the wired `IP4.DNS` entries from
`nmcli device show`. In `sudo nmtui`, edit the active wired connection.
Set manual IPv4 `10.10.0.5/24`, gateway `10.10.0.1`, the recorded DNS
servers and automatic connection. Save, deactivate and reactivate the
profile locally. Configure the [UniFi DNS record](../docs/network.md#required-dns-entries).

**Pi console** — Verify the address, default route and DNS. Record the
Ed25519 host fingerprint independently.

```sh
ip -4 addr show
ip -4 route show default
getent ahostsv4 deb.debian.org
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

**Workstation** — Use the management subnet `192.168.254.0/24` and
[load the shared key](coordinator-ssh-key.md#load-before-management-operations).
Confirm the selected name resolves to the intended Pi before connecting.

```zsh
getent ahostsv4 ups-aux.k8s-aux.lundmark.internal
```

Accept the SSH host key only if the fingerprint matches. The remote
command checks initial sudo access.

```zsh
ssh -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=ask \
  -o ControlPath=none -o IdentitiesOnly=yes -o ForwardAgent=no \
  -i support/ups/coordinator_ed25519.pub administrator@ups-aux.k8s-aux.lundmark.internal sudo -n id -u
```

Expect `0` for passwordless sudo. If sudo explicitly requires a password,
use the exception below. Resolve all other errors first. Ansible and
password delivery require trusted host keys. An `ansible_host` override
affects only Ansible.

## Bootstrap and hardening

Confirm SSH works from `192.168.254.0/24` and keep console access.
**Bootstrap replaces all administrator authorized keys with the shared
key and grants passwordless sudo.** [Migrate an older identity](coordinator-ssh-key.md#authorize-on-the-pis)
first. Hardening owns the full SSH and nftables configurations. There is
no timed rollback.

With passwordless sudo, run both plays in order with one command.

```zsh
make -C support/ups apply HOST=ups-aux
```

**Only when first bootstrap needs a sudo password**, use this sequence
instead. Enter the existing password at Ansible's prompt. The second
play runs only after passwordless access passes.

```zsh
make -C support/ups bootstrap HOST=ups-aux ASK_BECOME_PASS=1 &&
  make -C support/ups harden HOST=ups-aux
```

Both plays reconnect and verify access. Bootstrap also installs Python
prerequisites and allows three minutes for console login. The [hardening
policy](../docs/security/coordinator-hardening.md) covers firewall rules,
updates and memory protections. Neither play reboots the Pi.

## Reboot and verify

**Reboot manually after initial hardening or changes to boot settings,
swap or radios.** For other updates, skip to verification. Before rebooting
`ups-aux`, confirm no Trust boot is in progress. Restarting clears KMS
authorization and disables the TLS listener.

```zsh
ssh -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -o ForwardAgent=no \
  -i support/ups/coordinator_ed25519.pub administrator@ups-aux.k8s-aux.lundmark.internal \
  sudo -n systemctl reboot
```

**Verification** — After any reboot, wait for SSH to return. Run
[`verify-hardening`](#check-or-update-an-installed-coordinator) and stop
on failure before supplying secrets. Handle Raspberry Pi vendor kernel
and firmware updates separately.

- On a fresh install, [apply the preserved password](coordinator-passwords.md#apply-to-an-existing-coordinator)
  and verify console login while keeping SSH available. Record the host,
  repository revision, Imager, OS, Python and Ansible versions and results.
- Only `ups-aux` continues to [KMS installation or reauthorization](../docs/installation/01-main-coordinator.md).
  NUT, exporters and [shutdown tests](../docs/layout.md#power-loss-shutdown-and-manual-startup)
  remain pending.

## Recovery

- **No SSH** — Check power, first boot, VLAN, address and DNS from the console.
  Verify the agent with `make -C support/ups ssh-key-check`.
- **Changed fingerprint** — Verify the replacement key independently on
  the console or the powered-off card before removing an old known-hosts entry.
- **Ansible failure** — Check sudo and package access. Recreate the scoped
  environment with the pinned Python if the interpreter or dependencies changed.
- **Lost access** — Repair locally or reimage the identified card.
  Preserve the wrapped credentials. Base setup alone cannot restore KMS.
