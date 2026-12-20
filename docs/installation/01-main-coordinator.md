# 01 - Main coordinator

`ups-aux` serves Trust's Talos bootstrap KMS at
`kms.k8s-aux.simlun.se` (`10.10.0.5:443`). Trust needs it to unlock
`STATE` and `EPHEMERAL`. Backup uses the [adapter on Trust](trust-talos-kms.md).

| Situation | Start here |
| --- | --- |
| Running coordinator or service restart | [Check status and authorize TLS if needed](#authorize-and-verify-the-locked-tls-listener). |
| Trust needs to boot | Check the locked listener, then [open the boot window](02-trust.md#console-and-boot-verification). |
| New coordinator, replacement card or service update | [Stage the locked service](#stage-the-locked-service). Preserve the existing Trust key. |
| Certificate problem | [Recover the production state](trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery). |

## Authorize and verify the locked TLS listener

Run from the homelab root on the management workstation. Use the
[workstation tools](#prepare-the-workstation), trusted SSH host key and
local agent. Check DNS and time independently of Trust. If the SSH key
is missing or its one-hour agent lifetime expired, [load it](../../runbooks/coordinator-ssh-key.md#load-before-management-operations)
with `make -C support/ups ssh-key-load`.

```zsh
make -C support/ups -j1 verify-hardening kms-tls-status HOST=ups-aux
```

Expect zero changes and no failures. On 2026-12-20 all seven tasks
passed, `kms_state` was `locked` and `tls_state` was `active`.

- **KMS active** — Check `make -C clusters/trust kms-window-status`.
  Investigate unexpected authorization. Let an authorized boot finish,
  then run `make -C clusters/trust -j1 kms-window-lock kms-window-status`.
- **KMS locked, TLS active** — Run `make -C support/ups kms-tls-check HOST=ups-aux`.
- **KMS locked, TLS disabled** — After a restart or certificate invalidation,
  authorize and check the current daemon with the workstation YubiKey.

```zsh
make -C support/ups -j1 kms-tls-authorize kms-tls-status kms-tls-check \
  HOST=ups-aux ACME_EMAIL=acme@simlun.se
```

Authorization recovers the existing production record, checks renewal
and publishes any changes before delivering the TLS key and chain.
Follow the touch prompts for ACME state, the Cloudflare token and any
updated record. If interrupted, inspect `kms-tls-status` before retrying.
An active listener refuses another authorization.

Confirm active TLS at `10.10.0.5:443`, fingerprint, certificate expiry
and locked KMS. From the [allowed management network](../network.md#trust-kms-listener-admission),
expect a pass for hostname and system trust with Seal and Unseal both
reporting `FAILED_PRECONDITION`. On failure check DNS, time, firewall,
certificate validity and window status.

**Leave KMS locked until Trust needs to boot.** The [Trust boot procedure](02-trust.md#console-and-boot-verification)
opens the window for at most one hour and closes it after unlock.
Locking leaves TLS active. See [coordinator sessions](../security/coordinator-sessions.md).

## Prepare the workstation

Use an [already provisioned YubiKey](00-yubikey-setup.md).
Complete the [UPS workstation prerequisites](../../runbooks/ups-coordinator-base-setup.md#1-prepare-the-ubuntu-2204-workstation).
Once per workstation, prepare the pinned submodules and tools while online.

```zsh
git submodule update --init -- tools/homelab-hsm secrets/wrapped &&
  make python-tools &&
  make -C support/hsm kms-rehearsal-tools
```

Preserve independent access to the wrapped SSH key, Cloudflare token,
Trust node key and Talos identity. Confirm the [recovery inputs](../security/trust-bootstrap-kms.md#independent-coordinator-loss-recovery-gate)
before taking a working coordinator offline. A full coordinator-loss drill
remains outstanding.

## Stage the locked service

[Prepare the workstation](#prepare-the-workstation). On new hardware or
a replacement card, complete the [shared base setup](../../runbooks/ups-coordinator-base-setup.md)
for `ups-aux` first. Verify the SSH host key, hardening and console access.
For a service update, schedule downtime with KMS locked. Changed service
files can restart the daemon and discard its in-memory authorization.

With the coordinator SSH key loaded, install the Certbot helpers and
KMS service in order on `ups-aux` only.

```zsh
make -C support/ups -j1 kms-acme-tools kms-stage kms-tls-status HOST=ups-aux
```

The [service play](../../support/ups/ansible/playbooks/kms-stage.yaml)
installs the runtime, applies the scoped firewall, verifies the unit
and checks for an empty boot window. A fresh start has a new `instance`,
locked KMS and disabled TLS. An unchanged service may retain active TLS.

### Prepare Cloudflare and ACME

With the existing production record, go straight to [TLS authorization and verification](#authorize-and-verify-the-locked-tls-listener).
For first issuance or lost coordinator state, follow the [Certbot procedure](trust-kms-cloudflare.md)
first. Replacing the coordinator or its card never requires a new Trust node key.

## Enroll and authorize the Trust Pi KMS key

The [registration](../../scripts/homelab/trust_kms/registration.py) binds
`trust-cp1` UUID `00d03115-0000-0000-1000-000089261f6e` to
`homelab/v1/trust/kms/trust-cp1/r1`. For a rebuild or interrupted enrollment,
verify the original `secrets/wrapped/trust-cp1-kms-r1.json` with the YubiKey.

```zsh
make -C clusters/trust kms-key-verify
```

If missing, recover the original record from private storage or backup.
A new key cannot unlock existing disks. For a different board, stop and
[review registration and generation](../security/trust-bootstrap-kms.md#node-registration-and-records).

### First enrollment only

The installed Pi is already enrolled. The [enrollment helper](../../scripts/trust_kms_node_operator.py)
still checks the original maintenance address `10.10.0.246`. The current
[installer](02-trust.md#pi-installation-preflight) uses `10.10.0.10`.
**Stop if the helper address or registered UUID differs from the intended
Pi.** Reconcile the helper with the verified maintenance target before use.

Only for a new registration with no dependent disks, prepare the [private
checkout](../security/encrypted-record-storage.md#checkout-and-updates),
install the pinned tools with `make -C clusters/trust tools` and use the
trusted maintenance network.

```zsh
make -C clusters/trust kms-enroll
```

Touch to wrap the new 32-byte key and again to verify independent recovery.
Push the ciphertext to the private repository and pin its revision in the
parent before installing disks. Stage any registration change on the
coordinator and verify TLS before opening a window.

## Recovery drills

### Check key reuse across two windows

Reserve the coordinator for this test with no concurrent boots. Start
with active TLS and locked KMS. The probe checks rejection of an unknown
UUID, seals a public payload and recovers it after a lock and fresh
YubiKey authorization.

```zsh
(
  set -o pipefail
  make -C support/ups kms-tls-check HOST=ups-aux || exit 1
  trap 'make -C clusters/trust -j1 kms-window-lock kms-window-status || exit 1' EXIT
  make -C clusters/trust -j1 kms-window-open kms-window-status || exit 1
  sealed_probe=$(make -s --no-print-directory -C clusters/trust kms-probe-seal) || exit 1
  make -C clusters/trust kms-window-lock || exit 1
  make -C support/ups kms-tls-check HOST=ups-aux || exit 1
  make -C clusters/trust kms-window-open || exit 1
  printf '%s\n' "$sealed_probe" | make -C clusters/trust kms-probe-unseal || exit 1
)
```

Require the recovered-probe pass and final locked status with zero
remaining time and no authorized nodes. After interruption or a cleanup
failure, check `make -C clusters/trust kms-window-status` and close any
remaining test window with `make -C clusters/trust -j1 kms-window-lock kms-window-status`.

### Restart or revoke TLS

**This drops the listener and all boot authorization.** With no boot in
progress, record the current instance and confirm KMS is locked first.

```zsh
make -C support/ups -j1 kms-restart kms-tls-status HOST=ups-aux
```

Expect a new instance, TLS disabled and KMS locked. For a restart test,
confirm `make -C support/ups kms-tls-check HOST=ups-aux` fails, then [reauthorize and check TLS](#authorize-and-verify-the-locked-tls-listener).
For rollback, keep TLS disabled, preserve ciphertext, restore the previous
code and unit, and revert the KMS firewall rule before reapplying hardening.

## Additional KMS setup — TODO

Live authorization, explicit lock, one-hour expiry and encrypted Trust
boot passed. The [KMS contract](../security/trust-bootstrap-kms.md) defines the remaining checks.

- [ ] Review shared VLAN admission, independent DNS and time readiness.
- [ ] Verify startup without Trust or OpenBao, SSH disconnect, restart
  during an active window and independent coordinator replacement.
- [ ] Integrate process-lifetime DNS/ACME authorization, scheduled renewal
  and listener reload. Verify due production renewal and expired-state recovery.

## Final follow-up: coordinator memory review

- [ ] With swap disabled, check for leaks and unbounded growth at idle and
  during repeated authorization, worker teardown, renewal, reload and
  failure retries. Verify stable per-service and total memory use with
  headroom for concurrent services.
