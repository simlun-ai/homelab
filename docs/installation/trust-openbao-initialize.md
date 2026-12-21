# Initialize and unseal Trust OpenBao

**Trust is already initialized.** For a normal restart, [unseal](#unseal-and-verify).
If a replacement needs existing data, use [production recovery](../../runbooks/trust-openbao-restore.md)
even when the pod reports uninitialized. The restore helper owns the
temporary initialization and import.

Run from the homelab root on the Trust operator workstation with a YubiKey.
The [helper](../../scripts/trust_openbao.py) runs the CLI inside `openbao-0`
via `127.0.0.1:8200`, verifying TLS for `bao.k8s-aux.simlun.se`.

## Before initialization

Only proceed for a [new installation](trust-openbao.md#first-setup) with
a verified workload key, a new empty Raft claim and no prior bootstrap
records. Check the private checkout for local changes first.

```zsh
git -C secrets/wrapped status --short --branch
```

With a clean checkout, update the private branch and check the server.

```zsh
git -C secrets/wrapped switch main &&
  git -C secrets/wrapped pull --ff-only &&
  make -C clusters/trust openbao-status
```

Expect `Initialized: False. Sealed: True.` Stop if either wrapped bootstrap
record already exists or this server could have held data.

## Initialize once and publish the wrapped records

```zsh
make -C clusters/trust openbao-initialize
```

Touch as prompted. The helper verifies access to the workload key,
initializes Shamir with one share and threshold one, then separately
wraps and verifies the share and [initial root token](../security/openbao-unseal.md#manual-root-token-use).

Keep the helper running until both records verify. Retry wrapping failures
at its prompt while the response remains in memory. If interrupted after
the request, check `openbao-status` and the private checkout. Preserve the
claim and investigate a missing share before proceeding.

```zsh
git -C secrets/wrapped status --short --branch
```

Expect only `trust-openbao-unseal-share-1-r1.json` and
`trust-openbao-initial-root-token-r1.json`. [Push both records and pin
the private revision](../security/encrypted-record-storage.md#checkout-and-updates).

## Unseal and verify

After initialization or a normal restart, run the following command. It
refuses an uninitialized server and returns if OpenBao is already open.
If sealed, touch the YubiKey to recover the original share.

```zsh
make -C clusters/trust openbao-unseal
```

The helper verifies that OpenBao is unsealed before reporting `PASS`.
Use `make -C clusters/trust openbao-status` for a read-only check.
After a normal unseal, verify [HTTPS](trust-openbao-network.md#verify-https-and-publish-state).
During production recovery, keep Services held and follow the
[restore verification sequence](../../runbooks/trust-openbao-restore.md#import-and-unseal)
before admitting traffic.
