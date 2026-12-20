# Main coordinator rollout and verification

Archived on 2026-12-20 from the [runbook at `5b693c3`](https://github.com/simlun-ai/homelab/blob/5b693c3201091afc1ffb863182a0119fe4ee8692/docs/installation/01-main-coordinator.md).
These excerpts record earlier procedures and results. Use the [current runbook](../../../../docs/installation/01-main-coordinator.md) for operations.

## KMS verification checklist

The [Trust KMS contract](../../../../docs/security/trust-bootstrap-kms.md) records the
pinned Talos interface, session protocol and acceptance criteria.

- [x] Implement disposable software-only envelope/session tests for the approved behavior, with a fixed public vector. This verifies the envelope and session core.
- [x] Verify the [loopback gRPC-over-TLS rehearsal](../../../../support/hsm/README.md#trust-kms-loopback-rehearsal) on the operator workstation (Python 3.13.18, 2026-11-09).
- [x] Verify the [local authorization and worker rehearsal](../../../../support/hsm/README.md#trust-kms-loopback-rehearsal) on the operator workstation (three tests passed, 2026-11-09).
- [x] Verify the registered Pi can unlock both encrypted system volumes through the [coordinator endpoint](../../../../docs/network.md#trust-kms-endpoint-readiness) on cold boot (2026-11-15).
- [ ] Review shared VLAN admission rules, independent DNS and time readiness, and [coordinator recovery inputs](../../../../docs/security/trust-bootstrap-kms.md#independent-coordinator-loss-recovery-gate).
- [x] Stage the locked service on `ups-aux` and verify it reports an empty authorization window (2026-11-09).
- [x] Verify Certbot staging issuance, same-key renewal, RAM cleanup and public DNS on `ups-aux` (2026-11-10).
- [x] Validate the [wrapped staging state lifecycle](../../../../docs/installation/trust-kms-cloudflare.md#wrapped-staging-state-initialize-recover-and-recreate): coordinator-local import/initialization, default recovery, explicit recreation and archival. Coordinator-local import, default recovery/renewal, explicit recreation and recovery/renewal of the replacement passed on 2026-11-11. The helper reported coordinator-local archival on publication.
- [x] Validate [production certificate initialization and recovery](../../../../docs/installation/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery). Production initialization and recovery with system-trust verification passed on 2026-11-11; recovery reused the existing certificate and published no unchanged state. Actual due renewal remains unverified.
- [x] Validate [process-lifetime TLS authorization and the locked listener](../../../../docs/installation/01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener). Verified on `ups-aux` on 2026-11-11.
- [ ] Implement scheduled renewal/reload and integration of process-lifetime DNS/ACME authorization.
- [x] Verify [YubiKey authorization over SSH](../../../../docs/installation/01-main-coordinator.md#enroll-and-authorize-the-trust-pi-kms-key), explicit lock and one-hour window expiry. On 2026-11-16 the expired window had no authorized nodes and both RPCs reported KMS locked.
- [ ] Verify independent coordinator startup without Trust or OpenBao, SSH disconnect, restart during an active window and due production renewal under the [session policy](../../../../docs/security/coordinator-sessions.md).

## First locked service installation

After base hardening and SSH setup, run the dedicated play from the workstation:

```sh
make -C support/ups kms-stage HOST=ups-aux
```

The play uses the coordinator's Debian `python3-cryptography` package, installs
root-owned code, and enables `trust-kms.service` under a dedicated service
account. It verifies the installed unit with `systemd-analyze verify` and
requires the local status check to report a clean locked start.

To repeat the status check on the coordinator:

```sh
sudo /usr/bin/python3 -I -B /usr/local/lib/trust-kms/trust_kms_service.py status
```

Expect `state: locked`, a daemon instance ID, and `listener: disabled`.

## Listener rollout and restart results

Verified on `ups-aux` on 2026-11-11, including restart, the expected failed
network check while TLS was disabled, and successful reauthorization.
The TLS authorization leaves the node-key window locked.
A service restart starts locked with TLS disabled and requires fresh workstation
YubiKey authorization before accepting TCP connections.

From the homelab root, load the SSH identity, then update both code installations:

```sh
make -C support/ups kms-acme-tools HOST=ups-aux
make -C support/ups kms-stage HOST=ups-aux
make -C support/ups kms-tls-status HOST=ups-aux
```

## Trust Pi enrollment and two-window verification

The public registration binds the observed `trust-cp1` UUID
`00d03115-0000-0000-1000-000089261f6e` to generation
`homelab/v1/trust/kms/trust-cp1/r1`. Pi enrollment, independent key recovery, coordinator staging, and the locked
TLS check passed on 2026-11-12. Authorization, explicit lock, and key reuse across two windows passed on
2026-11-14.

With the Pi in maintenance mode at `10.10.0.246`, the private wrapped-record
submodule initialized, and the YubiKey connected, run from the workstation:

```sh
make -C clusters/trust kms-enroll
```

Enrollment verifies the live UUID, creates the 32-byte key once, and wraps it
in `secrets/wrapped/trust-cp1-kms-r1.json`. It then independently unwraps and
compares the recovered key. If the operation is interrupted after publication,
run `make -C clusters/trust kms-key-verify` to verify the existing record.
Review and commit the ciphertext in the private submodule and update the
parent pointer before installing any disk that depends on it. Keep the same
record for future boots and coordinator replacement.

Stage the updated coordinator service and reauthorize TLS after its restart.
With the coordinator SSH key loaded, use these workstation commands:

```sh
make -C clusters/trust kms-window-status
make -C clusters/trust kms-window-open
make -C clusters/trust kms-window-status
sealed_probe=$(make -s --no-print-directory -C clusters/trust kms-probe-seal)
make -C clusters/trust kms-window-lock
make -C support/ups kms-tls-check HOST=ups-aux
make -C clusters/trust kms-window-open
printf '%s\n' "$sealed_probe" | make -C clusters/trust kms-probe-unseal
make -C clusters/trust kms-window-lock
unset sealed_probe
```

The probe uses the gRPC dependencies from `make -C support/hsm kms-rehearsal-tools`.
It first checks rejection of an unregistered UUID, then seals a public payload.
Successful Unseal after reopening confirms that the same node key was recovered.
The workstation must be on an allowed management network.

Open requires the YubiKey to recover the enrolled record and sends the key over
host-verified SSH to the root helper. The request binds to the current daemon
instance and admits only the registered UUID and generation. The worker expires
after at most one hour. Explicit lock revokes the window and preserves TLS.
If an acknowledgment is lost, check status before retrying. To open again after
lock or expiry, recover the same record. The coordinator does not store it.
