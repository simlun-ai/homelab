# Trust OpenBao initialization and unseal

Archived on 2026-12-20 from the [runbook at `d8777a3`](https://github.com/simlun-ai/homelab/blob/d8777a396c269e03f9ca81a46a4c22c872048760/docs/installation/trust-openbao-initialize.md).
These excerpts describe the incremental rollout.

## Wrapped credentials

On 2026-11-21, the operator initialized the staged OpenBao server and
independently verified both wrapped records with the YubiKey. The records
were published to the private repository at `8932b41` and pinned on
`feat/trust-bootstrap` at [`a05d3b1`](https://github.com/simlun-ai/homelab/commit/a05d3b1).

## Unseal

On 2026-11-21, the operator unsealed the live server using the YubiKey-wrapped
share. The helper confirmed that OpenBao was initialized and unsealed.
A separate `make -C clusters/trust openbao-status` check returned
`Initialized: True. Sealed: False.`
