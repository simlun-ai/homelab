# Trust workload secrets rollout

Archived on 2026-12-20 from the [runbook at `d8777a3`](https://github.com/simlun-ai/homelab/blob/d8777a396c269e03f9ca81a46a4c22c872048760/docs/installation/trust-workload-secrets.md).
These excerpts describe the incremental rollout.

## ESO deployment

With Trust running and OpenBao unsealed, run from the homelab checkout:

```sh
make -C clusters/trust tofu-workload-plan
make -C clusters/trust tofu-workload-apply
make -C secrets validate
make -C clusters/trust openbao-eso-preview
make -C clusters/trust openbao-secrets-bootstrap
```

Expect the `external-secrets` namespace and Helm release in the plan.
Bootstrap uses the existing wrapped OpenBao root credential to create or
reconcile the mount, policies, and ESO roles. It leaves existing KV
entries intact.

## Backup reader grants

On 2026-12-18 Trust applied just those two Backup reader changes.
The issuer, roles and policies matched the inventory on readback.
The next preview reported zero operations. Backup later verified
[delivery through both readers](../../../../docs/installation/03-backup.md#publisher-and-reader-verification).

On 2026-12-19, the [Backup Headlamp rollout](../../../../docs/installation/03-backup.md#publisher-and-reader-verification)
added only the `backup-eso-headlamp-tls` policy and `headlamp-tls` JWT
role in the reader preview. Readback matched the inventory and the repeat
preview reported zero operations. Check the subject
`system:serviceaccount:headlamp:headlamp-tls-reader` and audience
`backup-eso-headlamp-tls`. Allow token self-lookup and read access to
`workload-kv/data/backup/headlamp/tls` only. Separately, bootstrap gives
`trust-workload-check` metadata access to this entry and configures the
Trust publisher. The seed policy stays unchanged.

## KV checks and seeding

On 2026-12-18, before adding the Garage server declarations, both
production operator policies matched the generated grants. All four
entries reported `PRESENT`. A repeat seed reported
`0 created, 2 unchanged, 2 externally managed`. Both Zot entries remained
at version 1 with unchanged creation times.

Later that day, only the new Garage RPC secret and administration token
reported `MISSING`. Seeding created both, left both Zot entries unchanged
and skipped Transit and Garage TLS. All six entries then reported `PRESENT`.
A repeat seed reported `0 created, 4 unchanged, 2 externally managed`.
