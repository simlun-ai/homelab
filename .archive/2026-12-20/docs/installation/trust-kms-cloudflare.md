# Coordinator DNS and certificate rollout

Archived on 2026-12-20 from the [runbook at `5b693c3`](https://github.com/simlun-ai/homelab/blob/5b693c3201091afc1ffb863182a0119fe4ee8692/docs/installation/trust-kms-cloudflare.md).
These excerpts record earlier procedures and results. Use the [current runbook](../../../../docs/installation/trust-kms-cloudflare.md) for operations.

## Original token policy reference

The coordinator token is named `homelab-ups-aux-dns`. The following Terraform
example was supplied by Cloudflare's UI when the operator created it. It
records the account, zone and DNS Edit permission identifiers; it contains
no token value and is safe to keep in this public repository. This is a
reference example, not a managed Terraform deployment. Applying it would
create another token.

```hcl
resource "cloudflare_account_token" "example_account_token" {
  account_id = "e6d011dde11a8647d3d5566992b4663c"
  name       = "homelab-ups-aux-dns"

  policies = [{
    effect = "allow"
    permission_groups = [{
      id = "4755a26eedb94da69e1066d98aa820be"
    }]
    resources = jsonencode({
      "com.cloudflare.api.account.zone.a74ff6069ccd972dde8045f939b14427" = "*"
    })
  }]
}
```

The provider's generated [`value` attribute](https://registry.terraform.io/providers/cloudflare/cloudflare/latest/docs/resources/account_token)
is the secret. Do not publish that value or Terraform state/plan files.
[Marking a value sensitive](https://developer.hashicorp.com/terraform/language/manage-sensitive-data)
does not remove it from Terraform state. Any future Terraform implementation
must meet the existing secret-storage policy before managing tokens.

## Staging lifecycle results

The earlier checkout-based staging lifecycle was verified by the operator on
2026-11-11: initialization, recovery/renewal, explicit recreation and recovery
of the replacement all passed, with three previous ciphertexts archived. The
revised coordinator-local tools play passed on 2026-11-11 (`ok=11`, `changed=3`,
no unreachable hosts or failures). YubiKey-verified import succeeded with local
files unchanged. Default recovery then fetched the Pi's ciphertext, renewed
successfully, verified the freshly wrapped update, and published it back on the
coordinator with reported archival of the previous ciphertext. Explicit
coordinator-local recreation and subsequent recovery/renewal of the replacement
also passed on 2026-11-11. Both reported verified ciphertext publication with
previous ciphertext archived on the Pi. **The full coordinator-local staging
lifecycle is verified.** Production issuance, a listener and a renewal timer
remain pending.

## Migration from the workstation

From the homelab root, import the existing record after YubiKey verification.
This refuses an existing coordinator record, preserves the exact ciphertext,
and does not contact ACME, modify local files, or commit anything:

```sh
make -C support/ups kms-acme-state HOST=ups-aux ACME_EMAIL=acme@simlun.se \
  ACME_STATE_MODE=import \
  ACME_IMPORT_RECORD="$PWD/secrets/wrapped/ups-aux-acme-staging.json"
```

Only the current record is imported; old workstation archives remain unchanged.
Do not commit those obsolete ACME staging files to the private repository.
After coordinator recovery succeeds, review and remove the old local staging
copies deliberately. The helper never deletes local files or rewrites Git
history. If previously committed, removing current files does not erase history;
no history rewrite is needed for these already wrapped staging records.

## Staging acceptance sequence

If there is no existing record to import, initialize once instead:

```sh
make -C support/ups kms-acme-state HOST=ups-aux ACME_EMAIL=acme@simlun.se ACME_STATE_MODE=init
```

Then run default recovery, explicit recreation, and recovery of the replacement:

```sh
make -C support/ups kms-acme-state HOST=ups-aux ACME_EMAIL=acme@simlun.se
make -C support/ups kms-acme-state HOST=ups-aux ACME_EMAIL=acme@simlun.se ACME_STATE_MODE=recreate
make -C support/ups kms-acme-state HOST=ups-aux ACME_EMAIL=acme@simlun.se
```

Expect fresh YubiKey touches for state recovery, DNS token recovery, wrapping
and independent unwrap verification. Each operation fetches the Pi's ciphertext
over host-verified SSH. Unwrapped state travels back over SSH to protected Pi
RAM; newly wrapped state goes back to the Pi after verification. No ACME state
files are written in the workstation checkout and no submodule pointer update
is needed. The private checkout is still required for the separate DNS token.
Recovery verifies renewal retains both account and TLS keys. For this staging
acceptance, the recovered certificate must still be valid. Missing or corrupt
state never silently triggers recreation. Recreate explicitly replaces identity;
if no old record exists, it reports that there is nothing to archive.

## Production issuance and recovery results

Production initialization and certificate-reuse recovery were verified on
2026-11-11. Actual production renewal/expiry remains unverified. This step
provisions the certificate identity only. It does not
start the KMS TCP listener, keep an authorized RAM workspace alive, or install
an automatic renewal timer. The existing locked local service stays in place.

Operator attempt (2026-11-11): the tools play passed (`ok=11`, `changed=3`,
no unreachable hosts or failures), but production initialization stopped after
starting Certbot issuance, before any wrapped publication was reported. A
native Certbot 4.0.0 reproduction exposed an INI-parser mismatch: Certbot writes
lineage metadata before `[renewalparams]`, which the original check rejected.
The corrected check handles that native layout; failures now identify the stage
without printing private parser/child output. The original suppressed error
does not independently establish its exact cause. The corrected-helper follow-up
below subsequently passed production initialization and recovery.

Production follow-up (2026-11-11): the updated tools play passed with `ok=11`,
`changed=1`, `unreachable=0`, `failed=0`. Production initialization verified the
certificate name, key, validity and system-trusted chain, then wrapped and
independently recovered state before storing ciphertext on the coordinator.
Default recovery passed all certificate checks, reused the existing certificate
because renewal was not due, and reported no state changes to publish. This
verified reuse without unnecessary wrapping, publication or archival. A live
due renewal and expired-state recovery remain separate acceptance checks.

## Original production sequence

From the homelab root, after loading the coordinator SSH identity:

```sh
make -C support/ups kms-acme-tools HOST=ups-aux

# Once: explicitly issue the real certificate, refusing existing production state.
make -C support/ups kms-acme-state HOST=ups-aux ACME_EMAIL=acme@simlun.se \
  ACME_ENVIRONMENT=production ACME_STATE_MODE=init

# Recover the same production account/key and check renewal only when due.
make -C support/ups kms-acme-state HOST=ups-aux ACME_EMAIL=acme@simlun.se \
  ACME_ENVIRONMENT=production
```

Expect a production certificate verification PASS, followed by verified wrapped
publication on initialization. On immediate recovery, expect reuse of the
existing certificate because renewal is not yet due. If the resulting snapshot
is identical, the workstation reports no state changes to publish and skips
extra wrapping and archival. If Certbot updates the state, fresh YubiKey
wrapping/independent recovery and coordinator-local archival still precede
publication. Do not force production reissuance for testing.
