# Cloudflare DNS-01 for Trust KMS

Certbot on `ups-aux` manages `kms.k8s-aux.simlun.se` independently of
Trust, OpenBao and cert-manager. For routine startup, [authorize TLS](main-coordinator.md#authorize-and-verify-the-locked-tls-listener).
That command arms twice-daily checks. Install the [coordinator
helpers](../docs/installation/01-main-coordinator.md#stage-the-locked-service) once. Run the
commands below from the homelab root with the SSH key loaded.

Use matching workstation and coordinator helpers. When updating the
workstation helpers, run `make -C support/ups kms-acme-tools HOST=ups-aux`
to update the coordinator. Preserve the existing wrapped record.
See the [certificate file flow](#certificate-file-flow-on-ups-aux) for
what stays on the SD card and what disappears on restart.

## Automatic renewal on ups-aux

The units install inactive. Each `kms-tls-authorize` prepares the timer before
activating TLS and retains the DNS token and recovered production snapshot
in [protected RAM](../docs/security/coordinator-sessions.md#production-renewal-workspace)
until renewal stops or this listener instance ends.

TLS authorization, standalone recovery and timer jobs let Certbot decide
when production renewal is due. Check `kms-renewal-status` for the installed
policy. If `production_renewal_paused` is true, these operations only verify
the existing certificate and require it to be valid. [Resume production
renewal](#resume-production-renewal) to enable Certbot on an authorized listener.

### Rehearse and authorize

Use this optional staging rehearsal to test DNS-01. For routine startup,
[authorize the installed listener](main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
directly. Keep production `init` and `recreate` out of the rehearsal.
Both can issue new certificates.

Use the management workstation with the YubiKey and trusted SSH agent.
Confirm KMS is locked and no Trust boot is in progress. Preserve the
wrapped records and saved public chain. Check the installed policy before
using the existing staging record. Updating paused helpers from this
checkout enables production renewal on the next timer run.

```zsh
make -C support/ups -j1 verify-hardening kms-tls-status kms-renewal-status HOST=ups-aux
```

Staging uses a separate account and leaves the production timer running.

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=staging ACME_STATE_MODE=recover
```

Require successful staging renewal with unchanged keys and verified
wrapped publication before proceeding. If the staging record is missing
or expired, use the [staging procedure](#wrapped-staging-state-initialize-recover-and-recreate)
first. This tests DNS-01 and the transient job. Staging never reaches
the production listener or timer.

Only install or update the listener if needed. If the running listener
already reports `reload_supported` and has an active renewal workspace,
[resume production renewal](#resume-production-renewal) if paused or
[verify the production check](#verify-the-production-check) directly.

For a listener update, schedule a service interruption with KMS locked. [Stage the listener](../docs/installation/01-main-coordinator.md#stage-the-locked-service)
and confirm `reload_supported` is true. Changed service code can restart
the daemon. If TLS is still active, [restart once](main-coordinator.md#restart-or-revoke-tls).
Expect locked KMS, disabled TLS, no mounted workspace and an inactive timer.

```zsh
make -C support/ups -j1 kms-stage kms-tls-status kms-renewal-status HOST=ups-aux
```

Once those checks pass, authorize this listener. Touch the YubiKey for
the production snapshot and DNS token. A single coordinator job arms
renewal and activates TLS. SSH can disconnect after acknowledgement.

```zsh
make -C support/ups -j1 kms-tls-authorize kms-tls-check kms-renewal-status HOST=ups-aux
```

Require locked RPCs, `mounted` and `credentials` true, timer `active` and
a next check. [Verify the production check](#verify-the-production-check).

### Resume production renewal

Wait for any running job to finish, then install the
[current policy](../scripts/trust_kms_acme_certbot.py) from the workstation.
An active timer picks up the policy on its next run without a restart or
another YubiKey touch.

```zsh
make -C support/ups -j1 kms-acme-tools kms-renewal-status HOST=ups-aux
```

Confirm `production_renewal_paused` is false. If TLS is disabled, return
to the [recovery procedure](#scheduling-and-recovery). For an authorized
listener, confirm `mounted` and `credentials` are true and the timer is
active with a next check.

### Verify the production check

Run the same job the timer starts. It can renew and reload a due certificate.

```zsh
make -C support/ups -j1 kms-renewal-check kms-renewal-status kms-renewal-smoke kms-tls-status cert-ttl HOST=ups-aux
```

The smoke check requires a successful job under the current authorization
and renewal policy. It compares the saved leaf, listener status and
a fresh trusted TLS handshake with HTTP/2.
It reads public check metadata without opening the credentials or
blocking a scheduled check. If a job is running, retry smoke after it ends.
Require `result` to be `success`, `last_check_mode` to be `certbot` and
the report to show `KMS saved + served`. A previous `verify-only` result
cannot pass under the new policy. If renewal is not due, expect the same
certificate and listener instance.

At the first naturally due renewal, compare `kms-acme-status` and
`kms-tls-status` before and after the check. Require a new matching fingerprint, later expiry and
the same listener instance.
Never force production issuance for a test.

### Verify a timer run

Record `last_started` and `next_check` from `kms-renewal-status`. Leave
the timer running without invoking `kms-renewal-check`. After the
scheduled job finishes, run these read-only checks.

```zsh
make -C support/ups -j1 kms-renewal-status kms-renewal-smoke kms-tls-status cert-ttl HOST=ups-aux
```

Check that `last_started` advanced during the scheduled window and that
the timer has a new `next_check`. Require `certbot` mode, `success` and
passing smoke. The manual and scheduled jobs share the same status, so
a manual run between observations makes the result inconclusive.

### Scheduling and recovery

The [timer](../support/ups/ansible/files/trust-kms-renew.timer) runs at
midnight and noon UTC with up to an hour of jitter. Certbot decides
when to renew. The timer and manual check start the same service.
A second start cannot run another copy. The scheduled job and standalone
Certbot jobs also share a single transient unit name.

- `kms-renewal-status` reports the workspace, timer, next check and job
  state. The systemd `result` can outlive an authorization. Use
  `last_check_mode` to identify a completed check in this workspace.
  Expect `certbot` normally and `verify-only` if paused.
  A null value means no current completion is recorded.
  A `publication-retry` result means the job finished saving and
  reloading an earlier renewal. Run another check before smoke.
- If a check fails, compare saved and served status and check DNS, time
  and system trust.
  The next check retries automatically. Use `kms-renewal-check` to retry
  sooner. After a storage error, restore SD card writes and retry before
  stopping renewal or restarting. The only copy of a renewed public
  chain may be in the renewal tmpfs. If publication succeeded but reload
  failed, the job first retries the saved chain, even when issuance is
  no longer due.
- After an interrupted authorization, let the coordinator job finish.
  Check both TLS and renewal status. If TLS is active and the timer and
  credentials are present, verify them with the check and smoke test.
  If renewal is missing, confirm KMS is locked, the timer is inactive
  and the workspace is unmounted. Repeat `kms-tls-authorize` with the
  YubiKey. An active listener can resume renewal with the same key.
- To clear a partial workspace or stop renewal alone, run
  `make -C support/ups -j1 kms-renewal-stop kms-renewal-status HOST=ups-aux`.
  Stop waits for enrollment under way and cancels delayed requests from
  earlier preflight checks. Expect no mount, credentials or active timer.
  TLS and any authorized boot window continue. Use this before replacing
  a production identity.
- Restart, reboot or certificate expiry ends authorization. Wait for
  locked KMS and disabled TLS before authorizing again. For an expired
  certificate, [resume renewal](#resume-production-renewal) if paused, then
  [recover over SSH](#check-an-existing-certificate) without
  the listener, Trust or OpenBao. Then authorize the listener again.
  The timer cannot recover keys on its own.

## Production certificate provisioning and recovery

| Situation | Action |
| --- | --- |
| Existing record, listener disabled | Authorize TLS directly. |
| Check or renew the certificate separately | Use production recovery below. It leaves the running listener unchanged. |
| First certificate for a new installation | [Prepare the DNS token](#cloudflare-configuration), then [issue once](../docs/installation/01-main-coordinator.md#first-issuance). |
| SD card lost or deliberate identity replacement | [Recreate the ACME identity](#replace-a-lost-production-identity) using the preserved DNS token. |

### Check an existing certificate

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=production ACME_STATE_MODE=recover
```

Touch the YubiKey for state and token recovery. Certbot renews only
when due. Expect the same account and TLS keys, matching hostname and chain,
current validity and system trust. The first successful recovery of a legacy
record creates its public chain file. Subsequent recoveries load the saved
chain before the renewal check. The helper reports `verified public certificate
saved` even when it skips writing an unchanged chain. Saving a same-key
renewal requires no further touch.

For [expiry and estimated renewal](cert-ttl.md), run
`make -C support/ups cert-ttl HOST=ups-aux`. The updated helper also reports
`saved_cert_not_before` to calculate the lifetime of the saved leaf.

Compare the saved certificate with the listener without running Certbot.

```zsh
make -C support/ups -j1 kms-acme-status kms-tls-status HOST=ups-aux
```

Compare `saved_fingerprint` and `saved_cert_not_after` with `fingerprint` and
`cert_not_after`. Null saved fields indicate no separate chain for the
current record. Null listener fields are expected while TLS is disabled.
If a separate renewal changed the saved certificate and the timer is
authorized, run [the renewal check](#scheduling-and-recovery) to reload it.
If renewal was stopped, [authorize again](#scheduling-and-recovery)
with KMS locked and no boot in progress.

[Natural renewal with live reload][coord-work] remains to be verified.
Expired-certificate recovery has been tested offline only.
With renewal enabled, recovery accepts an expired certificate after validating its
key, name, configuration and chain. Future-dated input fails. The result
must pass all current-time checks before publication.

### Replace a lost production identity

First check the current record and [local archives](#storage-and-failure-handling).
A failed recovery alone does not establish identity loss. If replacement
is necessary, confirm the DNS token, independent DNS and time, and access
to Cloudflare and Let's Encrypt. **This creates a new account and TLS key.**
Avoid repeated issuance and respect [rate limits](https://letsencrypt.org/docs/rate-limits/).

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=production ACME_STATE_MODE=recreate
```

Expect verified publication and archival of any previous ciphertext.
If absent, the helper reports nothing to archive. [Authorize the new
identity](main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
after restarting any active listener. Retain the original Trust node
KMS key and Talos identity.

## Cloudflare configuration

Reuse `secrets/wrapped/ups-aux-cloudflare-dns-api.json`. Restore a missing
record from the private repository or independent backup. For a new token,
follow [Cloudflare setup](https://developers.cloudflare.com/fundamentals/api/get-started/create-token/).
Use `homelab-ups-aux-dns` with **Zone → DNS → Edit** and **Zone Resources →
Include → Specific zone → simlun.se**. This grants zone-wide DNS writes.

Reserve the public TXT owner `_acme-challenge.kms.k8s-aux.simlun.se` for
[Certbot](https://github.com/certbot/certbot/blob/v4.0.0/certbot-dns-cloudflare/certbot_dns_cloudflare/__init__.py).
The [internal A record](../docs/network.md#required-dns-entries) points to
`10.10.0.5`. No public inbound listener is required. [Trust cert-manager](trust-cert-manager.md#prepare-the-wrapped-token)
uses a separate token and ACME accounts. Registered-domain limits are shared.

### Wrap and store the coordinator token

For a new token, use the [workstation tools](../docs/installation/01-main-coordinator.md#prepare-the-workstation)
and a clean, current private `main`. Enter the token only at the hidden prompt.

```zsh
"${HOMELAB_VENV:-$HOME/.local/share/homelab/venvs/homelab}/bin/homelab-wrap" \
  --key-id homelab/v1/support-aux/dns-api/cloudflare/r1 \
  --root-key golden-1 --output secrets/wrapped/ups-aux-cloudflare-dns-api.json
```

[Review and push the private record, then pin the revision](../docs/security/encrypted-record-storage.md#checkout-and-updates).
Keep plaintext out of shell history, transcripts, plans and state files.

## Wrapped staging state: initialize, recover and recreate

**Optional staging tests only.** `kms-acme-state` defaults to staging
and recovery. Staging and production have separate accounts, keys, CA
URLs and record formats. Never promote staging state to production.

Run only the command for the intended operation. Initialize once on an
empty store, or [import an existing staging record](#move-the-existing-staging-record-to-the-pi).

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=staging ACME_STATE_MODE=init
```

To test recovery with valid staging input, force renewal with the same keys.

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=staging ACME_STATE_MODE=recover
```

Only to test replacing the staging identity, run the following command.
Then repeat staging recovery and confirm archival and publication.

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=staging ACME_STATE_MODE=recreate
```

### Move the existing staging record to the Pi

For a legacy copy at the path below, import into an empty staging store
using an absolute path. The helper verifies the ciphertext with the YubiKey
and preserves its bytes. It leaves local copies untouched and skips ACME.

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=staging ACME_STATE_MODE=import \
  ACME_IMPORT_RECORD="$PWD/secrets/wrapped/ups-aux-acme-staging.json"
```

Verify staging recovery before retiring obsolete copies. Keep ACME
ciphertext and archives out of Git.

## Certificate file flow on ups-aux

**Saved** means the public chain on the SD card. **Served** means the
certificate a new TLS connection receives from the listener in memory.
Certbot's `live/` files exist only during a job. The diagram shows the
flow with production renewal enabled.

```text
1. At rest or after reboot                          SD card
   /var/lib/trust-kms/acme-production/
   +-- ups-aux-acme-production.json    wrapped Certbot snapshot
   +-- fullchain-<sha256>.pem          saved leaf + issuers
   +-- renewed-<pair>.pem              pending public chain, if any
   +-- archive/                        older wrapped identities, if any

   /var/lib/trust-kms/acme-staging/    separate staging account
   +-- ups-aux-acme-staging.json       wrapped snapshot only
   +-- archive/                        previous wrapped snapshots

2. kms-tls-authorize                                SSH + RAM
   wrapped JSON + saved PEM --> workstation + YubiKey <-- wrapped DNS token
                                      |
                                      | snapshot + saved PEM + token via SSH
                                      v
                      /run/trust-kms-acme/session/    private job tmpfs
                      restore keys, overlay saved chain, verify
                                      |
                                      v
                      workstation receives verified public chain
                          |
                          +--> save public PEM on SD card if changed
                          |
                          +--> coordinator authorization job over SSH
                               |
                               +--> /run/trustkmsrenew/credentials.json
                               |    root-only tmpfs, snapshot + token
                               +--> start and confirm timer
                               +--> key + chain via /run/trust-kms/tls.sock
                                    --> listener memory --> 10.10.0.5:443

3. Twice-daily check                                fresh job tmpfs
   credentials.json + saved PEM
             |
             v
   /run/trust-kms-acme/session/
             |
             +-- paused or unchanged --> discard job files
             |
             +-- renewed --> deploy hook verifies new fullchain.pem
                                    |
                                    v
                             deployed.pem in job RAM
                                    |
                             verify public chain
                                    |
                             renewed-<pair>.pem on SD
                             (SD write failed? keep under
                              /run/trustkmsrenew/ until retry)
                                    |
                             recheck and rename under lock
                                    v
   /var/lib/trust-kms/acme-production/fullchain-<sha256>.pem
             |
             +--> public chain only via /run/trust-kms/tls.sock
                  --> same listener, same key, new certificate

   successful check --> /run/trustkmsrenew/last-check.json
                        public metadata for the smoke probe
```

In the saved PEM filename, `<sha256>` is the digest of the wrapped JSON.
The [pending filename](../docs/security/encrypted-record-storage.md#production-public-certificate)
depends on both that digest and the previous saved chain. The next check
or workstation recovery can finish a pending SD write before invoking
Certbot. Only the scheduled job retries the RAM copy.
The workstation supplies the TLS key from the unwrapped snapshot during
authorization. The listener never reads Certbot files. Each scheduled
check first compares the saved and served certificates. If a reload
failed after the save, it retries the saved chain before checking renewal.
[Compare the fingerprints](#check-an-existing-certificate) without opening
any secret files.

### Inside one Certbot job

The [launcher](../support/ups/ansible/files/trust-kms-acme-state) mounts
a private `noswap` tmpfs for each job. The host's `/etc/letsencrypt/` is
inaccessible to the job. Below, `<host>` is `kms.k8s-aux.simlun.se` and
`N` is the generation number in each archived filename. The server
certificate (`cert.pem`) and issuers (`chain.pem`) together make up
`fullchain.pem`. The TLS private key lives in `privkey.pem`.

```text
/run/trust-kms-acme/session/
+-- config/
|   +-- accounts/.../private_key.json       ACME account key
|   +-- renewal/<host>.conf                 renewal settings
|   +-- live/<host>/                        symlinks into archive/<host>/
|   |   +-- cert.pem      -> ../../archive/<host>/certN.pem
|   |   +-- chain.pem     -> ../../archive/<host>/chainN.pem
|   |   +-- fullchain.pem -> ../../archive/<host>/fullchainN.pem
|   |   +-- privkey.pem   -> ../../archive/<host>/privkeyN.pem
|   +-- archive/<host>/                     numbered PEM files in RAM
+-- cloudflare.ini                          DNS token when Certbot runs
+-- work/                                   Certbot working files
+-- logs/                                   Certbot logs
+-- previous.pem                            before scheduled renewal
+-- deployed.pem                            verified deploy hook output
```

If [renewal is paused](#automatic-renewal-on-ups-aux), production
checks finish before creating `cloudflare.ini`, `previous.pem` or
`deployed.pem`. The entire job tree disappears on exit, including
`config/archive/`. The SD card's `archive/` holds encrypted JSON records.

| Event | What remains on `ups-aux` |
| --- | --- |
| First production issuance or recreation | The workstation wraps and verifies the new snapshot. The coordinator saves the public chain and wrapped JSON. TLS activation is a separate step. |
| Staging issuance or renewal | Only wrapped state and any previous wrapped records under `/var/lib/trust-kms/acme-staging/`. Staging never feeds the listener. |
| Standalone production recovery | The public PEM is saved if needed. The job leaves the running listener and timer alone. |
| Same-key production renewal | The saved PEM changes at the same path. The wrapped JSON and `credentials.json` keep their original snapshot. The next job overlays the newer PEM. |
| SSH disconnect or KMS boot window closes | The listener and renewal credentials stay in RAM. |
| `kms-renewal-stop` | Renewal credentials and in-flight job files disappear. The listener keeps its key and chain. |
| Listener restart, TLS expiry or reboot | Only the SD-card files survive. TLS and renewal need fresh workstation authorization. |

## Storage and failure handling

The [profiles](../scripts/trust_kms_acme_profile.py) use root `golden-1`.
Only the coordinator stores these records, under `/var/lib/trust-kms/`.

| Directory | Current file | Wrapping key ID under `homelab/v1/` |
| --- | --- | --- |
| `acme-staging/` | `ups-aux-acme-staging.json` | `support-aux/acme/staging/r1` |
| `acme-production/` | `ups-aux-acme-production.json` | `support-aux/acme/production/r1` |

Production also stores `fullchain-<sha256>.pem` beside the wrapped record.
The filename uses the digest of that record. Only the matching file is used.
If absent, recovery starts from the original certificate in the snapshot
and may renew again. If a saved chain is invalid or mismatched, stop and
inspect the pair before retrying. Preserve both files during updates.
With renewal enabled, an expired certificate can be renewed without recreating the identity.

Each root-only directory retains previous ciphertext in `archive/` without
automatic pruning. The workstation verifies replacements before sending
them over SSH. The Pi rejects stale updates and archives the previous
record before atomic replacement. Archive failure blocks replacement.
After lost acknowledgment, inspect the current record and archive before
retrying. See the [storage policy](../docs/security/encrypted-record-storage.md#acme-state-replacement).

Only the Certbot configuration tree is wrapped. The per-job DNS file,
logs and work files disappear with the transient job even on failure.
[Automatic renewal](#automatic-renewal-on-ups-aux) retains a separate copy
of the inputs in protected RAM. Issuance may have succeeded before a
verification or publication failure. Check the last completed stage and
recover existing state before considering another issuance.

[coord-work]: ../.worklog/doing/automate-trust-coordinator-certificate-renewal.md
