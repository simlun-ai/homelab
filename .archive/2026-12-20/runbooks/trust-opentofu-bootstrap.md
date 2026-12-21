# Trust LocalPV rollout

Archived on 2026-12-20 from the [runbook at `f79956c`](https://github.com/simlun-ai/homelab/blob/f79956ca9219249750bc6aea29d2876f0c8d4757/runbooks/trust-opentofu-bootstrap.md).
These excerpts describe the incremental rollout.

## First installation

Expect the `openebs-zfs` namespace, the standalone `zfs-localpv` Helm
release, and the non-default `trust-zfs-rehearsal` StorageClass to be
created on the first run. The class uses `trust-data`, native ZFS
datasets, `WaitForFirstConsumer`, and `Delete` for the disposable test.
The [cert-manager runbook](../docs/installation/trust-cert-manager.md#review-and-apply-trust-infrastructure) lists that installation's additions. Check for unexpected changes before applying.

```sh
make -C clusters/trust tofu-apply
```

## Retained storage

For an existing Trust installation whose latest plan reports no changes,
review a new `make -C clusters/trust tofu-plan` for exactly one addition,
`kubernetes_storage_class_v1.zfs_retain`. Apply it with the same
`tofu-apply` workflow and commit the updated encrypted state.
