# Cloudflare DNS-01 for Trust KMS

Certbot on `ups-aux` manages `kms.k8s-aux.simlun.se` independently of
Trust, OpenBao and cert-manager. Run commands from the homelab root on
the [management workstation](../docs/installation/01-main-coordinator.md#prepare-the-workstation)
with the coordinator SSH key loaded. Use matching workstation and
coordinator helpers.

| Task | Procedure |
| --- | --- |
| Routine startup | [Check the listener and authorize TLS](main-coordinator.md#authorize-and-verify-the-locked-tls-listener) |
| Install or update | [First installation](../docs/installation/01-main-coordinator.md#stage-the-locked-service), [service update](main-coordinator.md#replace-a-card-or-update-the-service) or [ACME helpers only](#resume-production-renewal) |
| Check renewal | [Observe the timer](#verify-a-timer-run) or [start a check manually](#verify-the-production-check) |
| Rehearse DNS-01 | [Use the separate staging account](#wrapped-staging-state-initialize-recover-and-recreate) |
| Inspect or recover a certificate | [Compare saved and served certificates](#compare-saved-and-served-certificates), [recover over SSH](#production-certificate-provisioning-and-recovery) or [trace the files](#certificate-file-flow-on-ups-aux) |

## Automatic renewal on ups-aux

The units install inactive. TLS authorization starts the [timer](../support/ups/ansible/files/trust-kms-renew.timer)
and keeps the production snapshot and DNS token in [protected RAM](../docs/security/coordinator-sessions.md#production-renewal-workspace).
The timer runs at midnight and noon UTC with up to an hour of jitter.
Certbot decides when renewal is due. If `production_renewal_paused` is
true, authorization, recovery and scheduled checks require a valid existing
certificate and stop before running Certbot.

### Resume production renewal

Use this procedure to update the ACME helpers or lift a pause. Preserve
the wrapped record and saved public chain. Wait for any running job to
finish, then install the [current policy](../scripts/trust_kms_acme_certbot.py) from the workstation.
An active timer picks up the policy on its next run without a restart or
another YubiKey touch.

```zsh
make -C support/ups -j1 kms-acme-tools kms-renewal-status HOST=ups-aux
```

Confirm `production_renewal_paused` is false. If TLS is disabled, return
to the [recovery procedure](#scheduling-and-recovery). For an authorized
listener, [check the timer](main-coordinator.md#check-the-listener-and-timer)
and run the production check below.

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

For a natural renewal, [compare the saved and served certificates](#compare-saved-and-served-certificates)
before and after the check. Require a new matching fingerprint, later
expiry and the same listener instance. Never force production issuance
for a test.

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

The timer and manual check start the same service.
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
  Run `make -C support/ups -j1 kms-tls-status kms-renewal-status HOST=ups-aux`.
  If TLS is active and the timer and credentials are present,
  [verify the production check](#verify-the-production-check).
  If renewal is missing, confirm KMS is locked, the timer is inactive
  and the workspace is unmounted. [Authorize TLS](main-coordinator.md#authorize-tls)
  with the YubiKey to restore renewal using the existing key.
- To clear a partial workspace or stop renewal alone, run
  `make -C support/ups -j1 kms-renewal-stop kms-renewal-status HOST=ups-aux`.
  Stop waits for enrollment under way and cancels delayed requests from
  earlier preflight checks. Expect no mount, credentials or active timer.
  TLS and any authorized boot window continue. Use this before replacing
  a production identity.
- Restart, reboot or certificate expiry ends authorization. Wait for
  locked KMS and disabled TLS before authorizing again. The timer cannot
  recover keys on its own. Use the recovery table below.

## Production certificate provisioning and recovery

| Situation | Action |
| --- | --- |
| Valid certificate, listener disabled | [Authorize TLS](main-coordinator.md#authorize-tls). |
| Expired certificate | [Recover over SSH](#check-an-existing-certificate) before authorizing TLS. |
| Check or renew the certificate separately | Use production recovery below. It leaves the running listener unchanged. |
| First certificate for a new installation | [Prepare the DNS token](#cloudflare-configuration), then [issue once](../docs/installation/01-main-coordinator.md#first-issuance). |
| SD card lost or deliberate identity replacement | [Recreate the ACME identity](#replace-a-lost-production-identity) using the preserved DNS token. |

### Check an existing certificate

Recovery uses SSH independently of the listener, Trust and OpenBao.
For an expired certificate, [resume production renewal](#resume-production-renewal)
if paused. Recovery checks the existing key, hostname, configuration and
chain. It accepts expired input for renewal and rejects future-dated input.
Only a currently valid, trusted result can be published.

```zsh
make -C support/ups kms-acme-state HOST=ups-aux \
  ACME_ENVIRONMENT=production ACME_STATE_MODE=recover
```

Touch the YubiKey for state and token recovery. Expect the same account
and TLS keys, matching hostname and chain, current validity and system
trust. The helper reports `verified public certificate saved` even if the
chain is unchanged. Saving a same-key renewal needs no further touch.
If TLS is disabled, [authorize the listener](main-coordinator.md#authorize-tls)
when ready.

### Compare saved and served certificates

These read-only checks leave Certbot and the listener alone. Use
[cert-ttl](cert-ttl.md) for expiry and estimated renewal.

```zsh
make -C support/ups -j1 kms-acme-status kms-tls-status HOST=ups-aux
```

Compare `saved_fingerprint` and `saved_cert_not_after` with `fingerprint` and
`cert_not_after`. Null saved fields indicate no separate chain for the
current record. Null listener fields are expected while TLS is disabled.
If a separate renewal changed the saved certificate and the timer is
authorized, run [the renewal check](#verify-the-production-check) to reload it.
If renewal was stopped, [authorize again](#scheduling-and-recovery)
with KMS locked and no boot in progress.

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

**Optional DNS-01 rehearsal.** Use the YubiKey with KMS locked and no
Trust boot in progress. Preserve the existing records. Check hardening,
listener and timer status first.

```zsh
make -C support/ups -j1 verify-hardening kms-tls-status kms-renewal-status HOST=ups-aux
```

Staging leaves the production timer and listener alone. Wait for any
running job to finish. `kms-acme-state` defaults to staging recovery.
Never promote staging state to production. Production `init` and
`recreate` can issue real certificates.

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

Require unchanged keys and verified publication of the wrapped staging
record. If the record has expired or you intend to test identity
replacement, recreate **only the staging identity**. Repeat recovery
and confirm archival and publication.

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

See the [public certificate storage rules](../docs/security/encrypted-record-storage.md#production-public-certificate)
for how a saved or pending PEM is matched to its wrapped identity.
The listener never reads Certbot files. [Compare the fingerprints](#compare-saved-and-served-certificates)
without opening any secret files.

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

Preserve the wrapped production record and matching public chain together.
If the chain is absent, recovery starts from the original certificate
in the snapshot and may renew again. If a saved chain is invalid or
mismatched, stop and inspect the pair before retrying.

After a lost acknowledgment or an archive error, inspect the current
record and its `archive/` directory. Issuance can succeed before a later
verification or publication failure. Check the last completed stage and
recover existing state before considering another issuance. See the
[record locations and replacement rules](../docs/security/encrypted-record-storage.md#acme-state-replacement).
