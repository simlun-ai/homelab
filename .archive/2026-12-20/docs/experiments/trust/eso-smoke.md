# External Secrets Operator access check

On 2026-11-22, the allowed ExternalSecret synced and recreated its
target Secret after deletion. The denied request returned HTTP 403
from OpenBao. The operator then deleted the test namespace.

The [historical checkout](https://github.com/simlun-ai/homelab/tree/e56fa741dee44b267690b8ff82c646317442bac4) contains the manifest,
OpenBao fixtures, and policy used by these commands.

## Verify the disposable ESO setup

```sh
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='apply -f openbao/eso-smoke.yaml'
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='-n eso-smoke wait --for=condition=Ready externalsecret/allowed --timeout=2m'
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='-n eso-smoke describe externalsecret/denied'
```

Confirm the denied request reports an OpenBao permission error. Both
test values should be present according to the inventory check. Verify
refresh by deleting the disposable target, waiting for recreation, and
checking that only the allowed Secret exists:

```sh
make -C clusters/trust trust-kubectl KUBECTL_ARGS='-n eso-smoke delete secret allowed'
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='-n eso-smoke wait --for=create secret/allowed --timeout=2m'
make -C clusters/trust trust-kubectl KUBECTL_ARGS='-n eso-smoke get secrets'
make -C clusters/trust trust-kubectl KUBECTL_ARGS='delete namespace eso-smoke'
```

Deleting the smoke namespace removes the Kubernetes fixtures. The two
disposable OpenBao values remain available for a repeat verification.
Record the live verification in the [Trust runbook](../../../../../docs/installation/02-trust.md), then
[publish the encrypted workload state](../../../../../docs/installation/trust-openbao.md#publish-encrypted-workload-state).
