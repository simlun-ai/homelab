# Encrypted-record storage

The shared SSH key and all three coordinator passwords are wrapped and
committed privately. [Trust KMS](../installation/01-main-coordinator.md)
is deployed on `ups-aux`.

## Authoritative records

Except for coordinator-local ACME/TLS state described below, keep authenticated
`homelab-wrap-v1` JSON records in the **private**
`simlun-ai/homelab-secrets` repository, mounted at `secrets/wrapped`.
Shared cryptography, read-only token access, the CLI, dependency pins, offline
bundles, and tests live separately in `simlun-ai/homelab-hsm`, mounted at
`tools/homelab-hsm`. The Python project remains named `homelab-secrets`, with
imports under `homelab_secrets`; these names do not identify the records repository.
The parent pins both submodules and stores no credential ciphertext itself.
The parent and code repositories are public. The records repository must remain private.

The public `secrets/manifest.json` lists identifiers, root generations and
paths relative to `secrets/`. Entries reserve filenames and do not imply records
exist or are deployed. There are no manifest checksums. Schema belongs to
[helper implementation](helper-implementation.md); cryptographic validation and
memory-only handling remain governed by [security.md](security.md).

Wrap and verify in memory before writing ciphertext. Never persist plaintext,
password hashes, private keys, HMAC responses, derived keys, or golden-key
material in any of the three repositories. Public SSH keys remain in the parent repository.
The first consumers are [coordinator passwords](../../runbooks/coordinator-passwords.md)
and the [shared SSH identity](../../runbooks/coordinator-ssh-key.md).

No production credential records were present at the split. Do not share a
recursive working-directory copy: it includes private files.

## Checkout and updates

For documentation, code installation, and tests, initialize only the code:

```sh
git clone https://github.com/simlun-ai/homelab.git
cd homelab
git submodule update --init --recursive -- tools/homelab-hsm
```

These commands do not require private access.
Operators additionally initialize the private records checkout:

```sh
git submodule update --init --recursive -- secrets/wrapped
git submodule status -- tools/homelab-hsm secrets/wrapped
```

GitHub access uses separately configured Git credentials, not the wrapped
coordinator SSH identity. Helpers reject a missing records checkout before
credential generation or recovery, and reject an unrelated old code checkout
at that path. New private credential commits descended from the parent pin are
allowed. Token setup and automated tests do not need
it; integration tests use public dummy material in temporary repositories.

The checkout is normally detached at the parent-pinned commit. Before generating
or updating credentials, switch to the private repository's `main` and update it:

```sh
git -C secrets/wrapped fetch origin
git -C secrets/wrapped switch main
git -C secrets/wrapped pull --ff-only origin main
```

Run the relevant credential helper. Review changes, then commit and push the
private repository's `main` **first**, then the parent pointer. For SSH-key creation,
first run `git add support/ups/coordinator_ed25519.pub` in the parent so the public
key is included in the same parent commit. Stage `secrets/manifest.json` only if
you changed its entries; credential generation does not update it.

```sh
git -C secrets/wrapped add -A
git -C secrets/wrapped commit
git -C secrets/wrapped push origin main
git add secrets/wrapped
git commit -m "Update wrapped credential reference"
git push
```

Never put ciphertext in the parent to work around missing private access.
Keep parent-pinned private commits reachable from the private repository's `main`.
After pulling
parent changes, repeat `git submodule update --init --recursive -- tools/homelab-hsm secrets/wrapped` to select both
pinned versions. Avoid `--remote` for normal recovery. Rerun `make python-tools`
after changing the code-submodule version. This installs the matching HSM
wheels from the submodule and fetches parent dependencies online. Record-only
updates do not require reinstalling Python. Preserve uncommitted
changes before switching versions.

## Coordinator deployment

The workstation reads the wrapped Trust node key and Cloudflare token
from the pinned private checkout. Keep these records available without
GitHub or OpenBao. The [authorization helpers](coordinator-sessions.md#workstation-authorization)
use verified SSH. Only the coordinator stores the ACME/TLS records and
their archives. Ansible installs the service and helpers. [Confirm whether the coordinator needs local copies](../../.worklog/todo/2-nice-to-have/reconcile-architecture-docs.md)
of the wrapped DNS and node records.

The password helper instead streams a password to the Pi, which stores its
normal account hash; SSH deployment installs only the public key.

Git history retains old ciphertext in the private repository.
Retention, rotation and rollback policy belongs to [rotation and rollback](rotation-and-rollback.md).

## ACME state replacement

Normal ACME startup recovers wrapped state. Initialization refuses an existing
record; explicit recreation creates new ACME/TLS identity material. Missing or
corrupt state is never an implicit recreation request. Verify the newly wrapped
replacement before archiving and atomically replacing the previous ciphertext.
An archive failure prevents replacement. If the old state is unavailable,
explicit recreation reports that no archive can be made. Node KMS keys and Talos
authority are outside this operation.

The [staging implementation](../../runbooks/trust-kms-cloudflare.md#wrapped-staging-state-initialize-recover-and-recreate)
keeps current ciphertext and archives solely under the coordinator's root-owned
`/var/lib/trust-kms/acme-staging/`. The explicit production profile uses
`/var/lib/trust-kms/acme-production/`, a separate current filename and wrapping
context. Production initialization and certificate-reuse recovery were verified
on the coordinator on 2026-11-11; [renewal and expiry tests][coord-work] remain open. Neither environment has a private manifest entry. The
workstation fetches ciphertext over
verified SSH, unwraps in memory with the YubiKey, and streams recovered state
back to protected coordinator RAM. When replacing an identity, the
workstation wraps and verifies the new snapshot before sending ciphertext. Compare-and-replace publication on
the Pi rejects stale sessions. There are no ACME records in the public manifest
or required Git copies. Losing the SD card is handled by explicit recreation
using the separately preserved Cloudflare token. Old local staging copies may
be imported; no automatic deletion or history rewrite occurs.

The [production listener](coordinator-sessions.md#tls-only-listener-authorization)
and separate public certificate storage are deployed on `ups-aux`.
[Deployment of scheduled renewal and listener reload][coord-work] remains pending. Every change to a wrapped record requires
fresh workstation and YubiKey operations. Never retain a raw HMAC response
or wrapping key for unattended updates.

### Production public certificate

The updated helpers keep the wrapped Certbot snapshot as the source of the
ACME account, TLS private key and trusted renewal configuration. It includes
the certificate from when the snapshot was made. Only the validated public
leaf and its issuers may be stored separately in plaintext. Staging continues
to use wrapped snapshots alone.

The [storage helper](../../scripts/trust_kms_acme_record.py) selects
`fullchain-<sha256>.pem` in the root-only production directory using the
SHA-256 digest of the exact wrapped record bytes. It checks system trust,
hostname, validity and certificate-only PEM encoding before atomic replacement.
It rejects updates if the record or saved chain changed since retrieval.
Recreation writes the new chain before switching the wrapped record, so a
failed switch leaves the previous pair selected.

Scheduled renewals stage the verified public chain as `renewed-<pair>.pem`
in that directory. The name binds it to the wrapped record and the previous
saved chain. Under the storage lock, scheduled checks and workstation
recovery revalidate the matching candidate and rename it over the saved
PEM. A different record or saved chain leaves that candidate unselected.
If the SD card rejects staging, the same public file can survive in the
renewal tmpfs until the next check or the end of authorization.

During recovery the [Certbot job](../../scripts/trust_kms_acme_state_remote.py)
uses the saved chain in its protected workspace before the renewal check.
It checks key continuity and rejects older issuance dates. Expired input
is allowed only for recovery. A successful same-key renewal updates the
public file without rewrapping the snapshot. See the [certificate file flow on ups-aux](../../runbooks/trust-kms-cloudflare.md#certificate-file-flow-on-ups-aux)
and [operator checks](../../runbooks/trust-kms-cloudflare.md#check-an-existing-certificate).

[coord-work]: ../../.worklog/doing/automate-trust-coordinator-certificate-renewal.md
