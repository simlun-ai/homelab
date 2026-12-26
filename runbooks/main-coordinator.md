# Operate the main coordinator

`ups-aux` serves Trust's Talos bootstrap KMS at
`kms.k8s-aux.simlun.se` (`10.10.0.5:443`). Trust needs it to unlock
`STATE` and `EPHEMERAL`. Backup uses the [adapter on Trust](talos-kms-adapter.md).

| Situation | Start here |
| --- | --- |
| Complete shutdown with intact installations | [Start the homelab](startup.md). |
| Running coordinator or service restart | [Check status and authorize TLS if needed](#authorize-and-verify-the-locked-tls-listener). |
| Trust needs to boot | Check the locked listener, then [open the boot window](trust.md#console-and-boot-verification). |
| New coordinator, replacement card or service update | [Prepare the replacement or update](#replace-a-card-or-update-the-service). Preserve the existing Trust key. |
| Certificate problem | [Recover the production state](trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery). |

## Authorize and verify the locked TLS listener

Run from the homelab root on the management workstation. Use the
[workstation tools](../docs/installation/01-main-coordinator.md#prepare-the-workstation), trusted SSH host key and
local agent. Check DNS and time independently of Trust. If the SSH key
is missing or its one-hour agent lifetime expired, [load it](coordinator-ssh-key.md#load-before-management-operations)
with `make -C support/ups ssh-key-load`.

```zsh
make -C support/ups -j1 verify-hardening kms-tls-status HOST=ups-aux
```

Expect zero changes and no failures. Check the returned KMS and TLS states.

- **KMS active** — Check `make -C clusters/trust kms-window-status`.
  Investigate unexpected authorization. Let an authorized boot finish,
  then run `make -C clusters/trust -j1 kms-window-lock kms-window-status`.
- **KMS locked, TLS active** — Run
  `make -C support/ups -j1 kms-tls-check kms-renewal-status HOST=ups-aux`.
  [Restore missing renewal](trust-kms-cloudflare.md#scheduling-and-recovery)
  if the timer or credentials are absent.
- **KMS locked, TLS disabled** — [Authorize TLS and verify the locked service](../docs/installation/01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
  with the workstation YubiKey.

`kms-tls-authorize` also starts
[automatic renewal](trust-kms-cloudflare.md#automatic-renewal-on-ups-aux).
Expect `production_renewal_paused` to be false. If true,
[resume production renewal](trust-kms-cloudflare.md#resume-production-renewal).
A restart clears both TLS and renewal authorization. Locking the KMS
window preserves both.

After an active listener passes its check, leave the window locked until
[Trust needs to boot](trust.md#console-and-boot-verification).

## Replace a card or update the service

Preserve independent access to the wrapped SSH key, Cloudflare token,
Trust node key and Talos identity. Confirm the [recovery inputs](../docs/security/trust-bootstrap-kms.md#independent-coordinator-loss-recovery-gate)
before taking a working coordinator offline. A [full coordinator-loss drill](../.worklog/todo/1-planned/prepare-independent-recovery.md)
remains outstanding.

[Prepare the workstation](../docs/installation/01-main-coordinator.md#prepare-the-workstation). On new hardware or
a replacement card, complete the [shared base setup](ups-coordinator-base-setup.md#image-a-new-or-replacement-card)
for `ups-aux` first. Verify the SSH host key, hardening and console access.
Preserve the [wrapped identity and saved public chain](trust-kms-cloudflare.md#storage-and-failure-handling) together.
For a service update, schedule downtime with KMS locked. Changed service
files can restart the daemon and discard its in-memory authorization.

[Stage the service](../docs/installation/01-main-coordinator.md#stage-the-locked-service)
and inspect its status. An unchanged service may retain active TLS.
With an existing production record, [check the listener](#authorize-and-verify-the-locked-tls-listener).
After loss of local state, [recover the ACME identity](trust-kms-cloudflare.md#replace-a-lost-production-identity)
before authorizing TLS.

## Enroll and authorize the Trust Pi KMS key

The [registration](../scripts/homelab/trust_kms/registration.py) binds
`trust-cp1` UUID `00d03115-0000-0000-1000-000089261f6e` to
`homelab/v1/trust/kms/trust-cp1/r1`. For a rebuild or interrupted enrollment,
verify the original `secrets/wrapped/trust-cp1-kms-r1.json` with the YubiKey.

```zsh
make -C clusters/trust kms-key-verify
```

If missing, recover the original record from private storage or backup.
A new key cannot unlock existing disks. For a different board, stop and
[review registration and generation](../docs/security/trust-bootstrap-kms.md#node-registration-and-records).

For a new board without dependent disks, follow [first enrollment](../docs/installation/02-trust.md#first-enrollment-only)
after validating the board in maintenance mode.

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
