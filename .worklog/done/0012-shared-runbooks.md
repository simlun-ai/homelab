# Shared operator runbooks

Continue the [installation cleanup](../done/0010-installation-guides.md)
on [PR #98](https://github.com/simlun-ai/homelab/pull/98). Organize the
runbooks by the task, with clear directions for each cluster.

- [x] Share workload secrets, Headlamp, OpenTofu and Talos KMS adapter
      procedures. Identify which cluster runs each command.
- [x] Separate certificate delivery from Trust ACME, fold the MetalLB
      checks into OpenBao networking and rename the Trust workload guide.
- [x] Update navigation and callers together, verify commands and links,
      run local CI and stage the documentation for review.

The [runbook index](../../runbooks/README.md) now separates shared procedures
from Trust and Backup services. The OpenTofu guide covers all four roots.
The cluster-specific recovery procedures still own the order for restoring
OpenBao, Zot and Garage.

The installation guides and runbooks retain all 188 code blocks. The
numbered guides keep their original command order. All 186 shell blocks
passed syntax checks and all 124 scoped Make targets exist. Active links,
rendered tables and local anchors passed review. Public inventory validation
passed and `CI_MOCK_SWAP=1 make ci` passed all 497 tests. No live operations ran.

The dated archive and completed worklogs are frozen. For the 25 links
there that still use these paths, see the [original runbooks at
`a0c8bb0`](https://github.com/simlun-ai/homelab/tree/a0c8bb00e9d48e88e0effe1f77a6d00119b3402b/runbooks)
or use the current guides below.

| Former name | Current guide |
| --- | --- |
| `trust-opentofu-bootstrap.md` | [OpenTofu](../../runbooks/opentofu.md) |
| `trust-metallb.md` | [MetalLB and DNS](../../runbooks/trust-openbao-network.md#metallb-and-dns) |
| `trust-talos-kms.md` | [Talos KMS adapter](../../runbooks/talos-kms-adapter.md) |
| `trust-workload-secrets.md` | [Workload secrets](../../runbooks/workload-secrets.md) |
