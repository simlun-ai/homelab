# Trust Backup KMS adapter rollout

Archived on 2026-12-20 from the [runbook at `d8777a3`](https://github.com/simlun-ai/homelab/blob/d8777a396c269e03f9ca81a46a4c22c872048760/docs/installation/trust-talos-kms.md).
These excerpts describe the incremental rollout.

## First registration

```sh
make -C clusters/trust tofu-workload-plan
```

For the first registration, expect one new Helm release,
`helm_release.talos_kms["backup"]`, and no other changes. Apply and wait for
the certificate and the adapter.

```sh
make -C clusters/trust tofu-workload-apply
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n talos-kms wait --for=condition=Ready certificate/talos-backup --timeout=5m'
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n talos-kms rollout status deployment/talos-backup --timeout=5m'
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n talos-kms get service/talos-backup'
```
