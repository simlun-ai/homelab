# Trust scheduled backup and restore rollout

Archived on 2026-12-20 from the [runbook at `d8777a3`](https://github.com/simlun-ai/homelab/blob/d8777a396c269e03f9ca81a46a4c22c872048760/docs/installation/trust-openbao-backup-operations.md).
These excerpts describe the incremental rollout.

## Rehearsal and jobs releases

Run from the homelab checkout root on the Trust operator workstation. Connect
the YubiKey and review the OpenTofu plan. Expect the rehearsal namespace and
two Helm releases to be added, with no changes to production OpenBao.

```sh
make -C clusters/trust tofu-workload-plan
```

```sh
make -C clusters/trust tofu-workload-apply
```
