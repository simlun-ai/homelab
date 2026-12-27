# Automate Trust coordinator certificate renewal

## Goal

Renew the production certificate for `kms.k8s-aux.simlun.se` on `ups-aux`
and reload the running listener without operator intervention after initial
workstation authorization. Keep renewal independent of Trust, OpenBao and
the one-hour KMS boot window.

## Deployed behavior on ups-aux

[TLS authorization](../../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
arms the twice-daily timer and retains the production snapshot and
Cloudflare token in protected RAM for this listener. Production renewal
is enabled. Manual and unattended Certbot checks both passed and reused
the existing certificate. Natural renewal with live reload is the last
live check.

## Earlier coordinator verification

- 2026-11-06 — Bootstrap, hardening, password delivery and local console
  login passed on `ups-aux`. SSH access used the shared coordinator key.
- 2026-11-08 — The operator selected per-node keys, explicit lock before
  replacement authorization, independent TLS and DNS-01, and separate
  software, Pi discovery, live boot and coordinator recovery exercises.
- 2026-11-09 — Loopback RPC, worker and control socket rehearsals passed
  on `simlun-x1`. The Trust Pi reported the same hardware UUID before and
  after the cold boot following removal of the UEFI RAM cap. The operator
  approved named Certbot files on protected `noswap` tmpfs. Ansible
  reached `ups-aux` by its UniFi hostname. The workstation and Pi
  resolved the KMS name to `10.10.0.5`.
- 2026-11-11 — The staging lifecycle passed with checkout-based storage,
  then with coordinator-local import, renewal, recreation and archival.
  Production issuance and recovery reused the same identity. The operator
  verified DNS, trusted TLS, locked RPCs, restart and reauthorization.
  The Pi reached TCP 443 from its static address during maintenance
  testing and returned to DHCP after rollback.
- 2026-11-12 — Trust node enrollment and independent key recovery passed.
- 2026-11-15 — Talos recovered from initial DNS failures and unlocked both
  system volumes over TLS.
- 2026-11-16 — The Pi retried while KMS was locked and unlocked both volumes
  on the same boot after authorization. The operator verified explicit
  lock and observed a one-hour boot window expire.
- 2026-12-20 — All coordinator hardening checks passed with zero changes.

## Storage decision

The operator chose to separate the renewable public certificate and chain
from the YubiKey-wrapped ACME account and TLS private keys. A routine
same-key renewal should survive a restart without another issuance or
a YubiKey touch to save it. Restart still requires workstation authorization
to recover the private keys and the separately wrapped Cloudflare token.

Changes to the protected record still require fresh YubiKey operations
under the [storage policy](../../docs/security/encrypted-record-storage.md#acme-state-replacement).
Never cache wrapping keys or raw HMAC responses.

## Storage checkpoint

The updated helpers use the existing wrapped snapshot as the source of
keys and trusted configuration. They select a [public chain](../../docs/security/encrypted-record-storage.md#production-public-certificate)
by the digest of that record. First recovery can start from the embedded
certificate. Subsequent recoveries load the saved chain into the protected
Certbot workspace before the renewal check. Staging still uses wrapped
snapshots alone.

The [offline rehearsal](../../tests/test_trust_kms_acme_chain.py) used a
disposable CA and simulated Certbot and SSH. It exercised renewal from
expired input, reuse across recovery with identical ciphertext, identity
replacement, stale updates, invalid files and interrupted publication.
OpenSSL performed the trust checks. The existing [Trust smoke test](../../clusters/trust/smoke-tests/lan_endpoints.py)
checks the live endpoint. The coordinator's new `kms-acme-status` reports
the saved fingerprint and expiry for comparison with `kms-tls-status`.

The focused KMS tests, `CI_MOCK_SWAP=1 make ci`, local link and anchor
checks, and Make dry runs passed. The Docker context and helper stage
already include the affected scripts, tests and Ansible playbook.

[Draft PR #102](https://github.com/simlun-ai/homelab/pull/102) contains
the storage checkpoint. Hosted CI passed.

On 2026-12-25 the operator installed the matching ACME helpers on
`ups-aux` and ran production recovery twice. The first run saved the
public chain separately. The second recovered with the saved chain.
Both runs verified the hostname, key, validity and system trust. Certbot
reused the existing certificate because renewal was not due. The wrapped
identity stayed unchanged. The helper reports “saved” even when it skips
writing identical bytes.

Both checks showed matching saved and served fingerprints and the same
expiry (2027-02-08 23:55:15 UTC). The listener instance stayed the same
with TLS active and KMS locked. This verified recovery and reuse.
A naturally due renewal, listener reload and recovery from expired input
still need live verification.

## Certificate lifetime report

The read-only [`cert-ttl` report](../../runbooks/cert-ttl.md) covers
`ups-aux`, Trust and Backup. It shows the start of validity, expiry and
expected renewal, with countdowns to both deadlines. It reads cert-manager
status across namespaces, compares saved and served certificates for known LAN services
and includes the Talos and Kubernetes APIs and their CAs. Backup imports
point to the issuing Trust namespace for renewal timing. The coordinator
uses Certbot's estimated eligibility date from the leaf's actual lifetime.
The ACME status helper now returns the saved validity start as well as expiry.
Pi, Metal and their coordinators have the same target without live inventory.

Offline tests covered the Make targets, simulated SSH and Kubernetes reads,
disposable certificates, renewal estimates, overdue dates, partial failures
and mismatched listeners. `CI_MOCK_SWAP=1 make ci` passed. The helper build
already copies the relevant directories. The Docker allowlist now includes
the Pi and Metal Makefiles for the target checks. Existing smoke tests
cover deployed services. The report adds no service or scheduled job.

The operator verified the original report on Trust. All 13 rows had valid
certificates, all nine cert-manager resources had renewal dates, and no
listener discrepancies were reported. The Talos API showed zero whole
days remaining. The revised report adds `NotBefore UTC` in column two and
shows hours and minutes for short countdowns.

The operator verified the revised report on Trust and Backup. All 13
Trust rows and seven Backup rows showed validity start dates. The Talos
API certificates had 18 hours and 19 hours remaining, respectively.
Backup's Headlamp and Garage validity dates matched their Trust publishers.
Neither cluster reported a mismatch between stored and served certificates.

On `ups-aux`, `cert-ttl` showed `KMS served` before the first recovery and
`KMS saved + served` after both runs. The estimated eligibility date was
2027-01-09. No automatic check was scheduled.

## Approved renewal design

The operator approved a [root-only production workspace](../../docs/security/coordinator-sessions.md#production-renewal-workspace)
on verified `noswap` tmpfs for the lifetime of TLS authorization.
The operator chose one [TLS authorization procedure](../../runbooks/trust-kms-cloudflare.md#automatic-renewal-on-ups-aux).
Each `kms-tls-authorize` starts twice-daily checks before TLS activation.
Staging and standalone recovery still use transient jobs. The supervisor
retains a fixed input snapshot and token between jobs. Certbot decides
when to renew. The deploy hook validates a public candidate inside the
isolated job. A root helper saves it and reloads the listener. There is
no additional long-running renewal daemon.

## Offline renewal checkpoint

The disposable [ACME tests](../../tests/test_trust_kms_acme_chain.py)
covered due renewal, reuse, expired input, unchanged ciphertext, missing
or mismatched hook output, account changes, invalid chains and retry
after publication succeeded but reload failed. The [workspace tests](../../tests/test_trust_kms_renewal.py)
covered failed enrollment, stale instances, permissions, overlap,
status and operator commands. The [listener rehearsal](../../support/hsm/kms_tls_listener_rehearsal.py)
used a real local control socket, gRPC and new TLS connections. It
verified a changed leaf during an open window, unchanged deadline and
normal locking at the original deadline.

A disposable offline x86-64 Debian 13 VM ran systemd 257 with the mount,
timer and isolated job launcher. With a stand-in service and a deliberately
blocked worker, renewal stop, service restart and an unexpected service
exit all removed the credentials and stopped the worker and timer.
The first restart test exposed an empty remount with an active timer.
The mount now requires an explicit authorization marker.

A second VM rehearsal used the actual KMS service on loopback, disposable
certificates and a simulated Certbot executable. Debian gRPC 1.51.1
initially aborted on a missing root bundle. Supplying the public bundle
fixed activation. The installed units passed `systemd-analyze verify`.
A changed certificate passed the hook, publication, reload and smoke
check on the original instance. A second check reused the certificate.
Restart returned locked KMS, disabled TLS and inactive renewal with
no workspace. These checks used no Cloudflare, ACME server or real keys.

The coordinator smoke check covers timer state and compares saved,
active and served leaf fingerprints. The [Trust LAN probe](../../clusters/trust/smoke-tests/lan_endpoints.py)
continues to verify the same endpoint independently over HTTP/2. No
new certificate was added to the TTL inventory.

`CI_MOCK_SWAP=1 make ci` passed after the Debian compatibility fix,
including the KMS rehearsals, Ansible checks and filtered build context.
The renewal Make dry runs, launcher shell syntax checks and local
documentation links and anchors passed.

## Temporary production renewal pause

The staging rehearsal used `PRODUCTION_RENEWAL_PAUSED = True` in the
[Certbot helper](../../scripts/trust_kms_acme_certbot.py). In that mode the timer still runs. TLS
authorization, standalone production recovery and scheduled jobs verify
the existing production certificate without invoking Certbot. Expired
input fails while paused. Staging renewal and explicit first issuance
or identity replacement are separate operations.

Offline tests verified that every successful authorization arms the timer,
paused recovery skips Certbot, and valid and expired certificates are
handled correctly. The due-only renewal and reload tests still exercise
the unpaused path. `CI_MOCK_SWAP=1 make ci` passed again.

## Local review fixes

The operator requested five separate local commits before rollout.

- [x] Serialize stop with enrollment and cancel delayed requests using
      the generation captured before workstation recovery.
- [x] Preserve verified renewal results across publication failures.
      Offline tests covered a busy lock, SD write failure, retries without
      a second order and rejection of stale or mismatched candidates.
- [x] Prepare the timer and activate TLS in one coordinator job. Test
      failed timer startup, lost replies and restoring missing renewal
      for the same locked listener.
- [x] Keep smoke checks independent of renewal locks and plaintext inputs.
      Test the CLI with unreadable credential data and a public chain
      read that fails if it attempts to take the storage lock.
- [x] Require a successful check for the current authorization and policy.
      Reject stale success after stop, an interrupted check, a policy
      change or a run that only retried publication.

`CI_MOCK_SWAP=1 make ci` passed with these fixes. A separate local
rehearsal used the real control socket and loopback TLS listener with
disposable certificates and simulated systemd and Certbot. The listener
kept its instance through reload, renewal stop and reauthorization.
Smoke rejected the prior policy and the previous authorization.

## Live rehearsal on 2026-12-26

The operator verified hardening, installed the paused helpers and renewal
units on `ups-aux` and renewed the staging certificate through DNS-01.
The staging job verified key continuity and independent recovery of the
new wrapped snapshot before publication.

After the listener update, KMS started locked with TLS disabled, reload
supported and the timer inactive. Authorization activated TLS on
`10.10.0.5:443`, preserved the wrapped production identity, mounted the
renewal workspace and armed the timer. The hostname and trust checks
passed. Seal and Unseal both reported locked KMS.

The operator started the renewal service manually at 20:35:10 UTC.
It returned `success` in `verify-only` mode. Smoke passed and the TTL
report showed `KMS saved + served`. The next timer run was scheduled for
2026-12-27. Use these values for comparison after renewal.

- Listener instance `c04b5067-3072-4002-b721-48e3f049dad2`
- SHA-256 fingerprint `f8e0b7b46b5b043a39ba784a12b35b0b0f62b448c707341e22e19c8fbdcb00ce`
- Expiry 2027-02-08 23:55:15 UTC and estimated renewal eligibility 2027-01-09

The checkout now sets `PRODUCTION_RENEWAL_PAUSED = False`. Scheduled
renewal tests use this default and still reject forced production issuance.
The focused tests, loopback TLS rehearsal, `CI_MOCK_SWAP=1 make ci`,
Make dry runs and local documentation link checks passed.

## Production check on 2026-12-26

The operator installed the helpers from `7e4f97e` on `ups-aux`. Only the
Certbot helper changed. Status showed `production_renewal_paused` false,
the workspace mounted, credentials present and the timer active.
[GitHub Actions](https://github.com/simlun-ai/homelab/actions/runs/52005711084)
passed for this commit.

At 20:44:51 UTC the operator started the production service with
`kms-renewal-check`. It returned `success` in `certbot` mode. Smoke passed
and the TTL report showed `KMS saved + served` with 44 days left. The
listener instance, fingerprint and expiry matched the baseline above.
TLS stayed active and KMS stayed locked. The service reused the existing
certificate. The production deploy hook and live reload remain unverified.

## First unattended check on 2026-12-27

The timer scheduled the check for 00:25:05 UTC. The [read-only checks](../../runbooks/trust-kms-cloudflare.md#verify-a-timer-run)
showed that `last_started` advanced from the previous manual run to
00:25:25 UTC. The service returned `success` in `certbot` mode and smoke
passed. The timer stayed active with its next check set for 12:57:49 UTC.

The TTL report showed `KMS saved + served` with 43 days left. The listener
instance, fingerprint and expiry matched the baseline. TLS stayed active
and KMS stayed locked.

## Documentation review on 2026-12-27

The [coordinator runbook](../../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
owns TLS authorization and the [Certbot runbook](../../runbooks/trust-kms-cloudflare.md)
owns staging, renewal and certificate recovery. The [independent recovery worklog](../todo/1-planned/prepare-independent-recovery.md)
covers the separate coordinator replacement drill. Local CI, link checks
and Make dry runs passed. Both certificate file diagrams were preserved.

## Next step

Keep this worklog active across [PR #102](https://github.com/simlun-ai/homelab/pull/102).
The TTL report estimates renewal eligibility on 2027-01-09. After natural renewal,
compare `kms-acme-status` and `kms-tls-status` against the baseline. Require
a new matching fingerprint, later expiry and the same listener instance.

## Plan

- [x] Trace the current workstation, Certbot and listener flows and identify
      the persistence decision.
- [x] Separate renewable public material from protected state in the design.
- [x] Define the public certificate file and document the narrow exception
      to ciphertext-only storage. Keep Certbot configuration and private
      material out of that file.
- [x] Implement and test publication and recovery with existing wrapped
      records, including first use, interrupted updates and expired input.
      Report the saved and served certificate fingerprints and expiry.
- [x] Implement, document and test the per-coordinator and per-cluster TLS
      lifetime report, including dynamic cert-manager discovery.
- [x] Verify the original report on Trust with the operator.
- [x] Show the validity start and test short and overdue countdowns.
- [x] Check the revised report on Trust and Backup with the operator.
- [x] Document how to [keep TLS certificate coverage current](../../AGENTS.md#keep-tls-certificate-coverage-current).
- [x] Check the revised report on `ups-aux` with the operator.
- [x] Verify first recovery and reuse with matching coordinator and
      workstation helpers on `ups-aux`. Compare saved and served status.
- [x] Agree on the renewal workspace, credential lifetime and scheduler.
- [x] Manage the root-only `noswap` tmpfs for one TLS authorization and
      destroy it when authorization ends. Test cleanup with jobs in flight.
- [x] Add the twice-daily systemd timer. Prevent overlapping runs and
      report status without secrets. Retry failed reloads even if Certbot
      has already renewed the certificate and skips the next issuance.
- [x] Use a trusted deploy hook to validate the renewed chain, hostname,
      dates and key continuity before publication and listener reload.
      Preserve the KMS window and its deadline. Stop serving an expired
      certificate if renewal fails.
- [x] Exercise renewal, reuse, invalid results, retries, reload and restart
      recovery offline with disposable fixtures. Check the certificate
      served to a new TLS connection and the KMS state across reload.
- [x] Update Ansible, operator commands, smoke checks and runbooks.
- [x] Diagram the [certificate file flow on ups-aux](../../runbooks/trust-kms-cloudflare.md#certificate-file-flow-on-ups-aux)
      across the SD card, private job filesystem, renewal workspace and listener.
- [x] Run local CI and verify Make targets, shell syntax and links.
- [x] Always arm renewal during TLS authorization. Pause production
      renewal while testing staging and expose the pause in status.
- [x] Rehearse on `ups-aux` with staging credentials. Verify the timer
      and smoke check with the operator while production renewal is paused.
- [x] Lift the pause in the checkout and test the production default.
- [x] Reinstall the helpers and verify a due-only production check and smoke.
- [x] Confirm an automatic timer run succeeds in `certbot` mode.
- [x] Consolidate the coordinator procedures, remove repeated status notes
      and check the documentation against the deployed credential lifetimes.
- [ ] Verify a naturally due production renewal on `ups-aux`. Compare the
      served fingerprint and expiry before and after reload.
- [ ] Record results, remaining follow-ups and the operator handoff. Close
      the worklog when verification is complete.

## Scope decision

The operator dropped the separate authorization failure review, lifecycle
drills, network and time review, and memory soak test from the plan.

On 2026-12-27 the operator dropped the live expired-certificate recovery
exercise. The [offline tests](../../tests/test_trust_kms_acme_chain.py)
cover expired input. Keep the [SSH recovery procedure](../../runbooks/trust-kms-cloudflare.md#check-an-existing-certificate)
for an actual expiry. Recovery from an expired certificate has not been
verified on the live coordinator.

## Sources

- [Coordinator credential lifetimes](../../docs/security/coordinator-sessions.md#separate-lifetimes)
- [Production Certbot lifecycle](../../runbooks/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery)
