# Cloudflare DNS-01 for Trust KMS

Certbot on `ups-aux` manages `kms.k8s-aux.simlun.se` independently of
Trust, OpenBao and cert-manager. For routine startup, [authorize TLS](main-coordinator.md#authorize-and-verify-the-locked-tls-listener).
That command already checks production renewal. Install the [coordinator
helpers](../docs/installation/01-main-coordinator.md#stage-the-locked-service) once. Run the
commands below from the homelab root with the SSH key loaded.

Use matching workstation and coordinator helpers. When updating the
workstation helpers, run `make -C support/ups kms-acme-tools HOST=ups-aux`
to update the coordinator. Preserve the existing wrapped record.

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

Touch the YubiKey for state and token recovery. Certbot renews only when
due. Expect the same account and TLS keys, matching hostname and chain,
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
If a separate renewal changed the saved certificate, schedule a
[restart and reauthorization](main-coordinator.md#restart-or-revoke-tls)
with no boot in progress. [Automatic renewal and reload][coord-work] remain pending.

[Due renewal and expired-certificate recovery][coord-work] still need live verification.
Recovery allows an expired certificate as input for renewal after validating its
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

### Storage and failure handling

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
An expired certificate can be renewed without recreating the identity.

Each root-only directory retains previous ciphertext in `archive/` without
automatic pruning. The workstation verifies replacements before sending
them over SSH. The Pi rejects stale updates and archives the previous
record before atomic replacement. Archive failure blocks replacement.
After lost acknowledgment, inspect the current record and archive before
retrying. See the [storage policy](../docs/security/encrypted-record-storage.md#acme-state-replacement).

Only the Certbot configuration tree is wrapped. The DNS credential, logs
and work files stay in the transient [protected RAM workspace](../docs/security/coordinator-sessions.md#workstation-authorization).
It disappears even on failure. Issuance may have succeeded before a
verification or publication failure. Check the last completed stage and
recover existing state before considering another issuance.

[coord-work]: ../.worklog/doing/automate-trust-coordinator-certificate-renewal.md
