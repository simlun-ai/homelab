# 01 - Main coordinator

`ups-aux` serves Trust's Talos bootstrap KMS at
`kms.k8s-aux.simlun.se` (`10.10.0.5:443`). Trust needs it to unlock
`STATE` and `EPHEMERAL`. Backup uses the [adapter on Trust](../../runbooks/talos-kms-adapter.md).

For a running service or a replacement card, use the
[coordinator runbook](../../runbooks/main-coordinator.md).
Preserve the Trust key and any existing ACME identity.

## Prepare the workstation

Complete the [coordinator workstation checks](../../runbooks/ups-coordinator-base-setup.md#workstation-setup).
The shared setup includes the gRPC probes and Trust clients.

Reuse the shared SSH key and the console password for `ups-aux`. Recover
missing records. Only if they have never existed, [create the SSH key](../../runbooks/coordinator-ssh-key.md#generate-once)
and [create the password](../../runbooks/coordinator-passwords.md#create-once-then-preserve).

## Install and harden the coordinator

Follow the [base setup for `HOST=ups-aux`](../../runbooks/ups-coordinator-base-setup.md#image-a-new-or-replacement-card)
through reboot and verification. Confirm the trusted SSH host key, a clean
hardening check and console login. Keep the workstation SSH agent available.
Check DNS and time independently of Trust.

## Stage the locked service

With the coordinator SSH key loaded, install the Certbot helpers and
KMS service in order on `ups-aux` only.

```zsh
make -C support/ups -j1 kms-acme-tools kms-stage kms-tls-status HOST=ups-aux
```

The [service play](../../support/ups/ansible/playbooks/kms-stage.yaml)
installs the runtime, applies the scoped firewall, verifies the unit
and checks for an empty boot window. Expect a new `instance`, locked
KMS and disabled TLS on first start. Stop on any other state.

### Prepare Cloudflare and ACME

Use the [dedicated coordinator DNS token](../../runbooks/trust-kms-cloudflare.md#cloudflare-configuration).
Follow the wrapping and publication steps there for a new token. Verify
internal DNS resolves the KMS name to `10.10.0.5` and the ACME challenge
name is reserved. If production state exists or may have been lost, use
[certificate recovery](../../runbooks/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery).

### First issuance

**This requests a real certificate.** Confirm there has never been a
production identity for this installation. Initialization refuses an
existing record.

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=production ACME_STATE_MODE=init
```

Require verified publication of the wrapped identity and public certificate before enabling the listener.

## Authorize and verify the locked TLS listener

With KMS locked and TLS disabled, authorize the listener with the YubiKey.

```zsh
make -C support/ups -j1 kms-tls-authorize kms-tls-status kms-tls-check kms-renewal-status HOST=ups-aux
```

Touch the YubiKey to recover the wrapped identity and Cloudflare token.
Authorization saves the verified public chain before
delivering the TLS key and chain. Same-key renewal leaves the wrapped
record unchanged. If interrupted, [compare the saved and active certificates](../../runbooks/trust-kms-cloudflare.md#check-an-existing-certificate)
before retrying.
Authorization starts twice-daily checks before activating TLS. Confirm
an active timer and a next check. With KMS locked, the same command can
[restore missing renewal](../../runbooks/trust-kms-cloudflare.md#scheduling-and-recovery)
on an active listener.
During the [staging rehearsal](../../runbooks/trust-kms-cloudflare.md#automatic-renewal-on-ups-aux),
`production_renewal_paused` is true and the existing certificate must be valid.

Confirm active TLS at `10.10.0.5:443`, fingerprint, certificate expiry
and locked KMS. From the [allowed management network](../network.md#trust-kms-listener-admission),
expect a pass for hostname and system trust with Seal and Unseal both
reporting `FAILED_PRECONDITION`. On failure check DNS, time, firewall,
certificate validity and window status.

<a name="enroll-and-authorize-the-trust-pi-kms-key"></a><a name="first-enrollment-only"></a>

Leave KMS locked. [02 · Trust](02-trust.md) checks the board and its
maintenance address before [first enrollment](02-trust.md#first-enrollment-only).
For a previously registered Pi, [verify the original key](../../runbooks/main-coordinator.md#enroll-and-authorize-the-trust-pi-kms-key).
