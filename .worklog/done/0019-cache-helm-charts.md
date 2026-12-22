# Cache Helm charts under a shared repository cache

Reuse verified public downloads across the [four OpenTofu roots](../../scripts/tofu_roots.py).
Trust and Backup use 16 chart filenames for nine distinct pins. OpenBao and its
restore release use the same archive under different local names.

## Plan and results

- [x] Add a disposable repository-root cache and exclude it from Git and Docker.
- [x] Verify HTTPS archives against committed checksums. Cache OCI manifests
      and chart layers by their own digest and verify the layer size.
      Bound reads and publish verified downloads atomically.
- [x] Symlink each release filename in the workspace to its verified cache
      entry. In a backend-free fixture using Trust's Kubernetes version,
      the pinned OpenTofu Helm provider rendered OpenBao, OpenBao restore
      and cert-manager through those links.
- [x] Scope provider downloads to `.cache/tofu-providers/<cluster>/`. A
      backend-free init with each cluster's committed provider requirements
      and lock file downloaded and executed both providers in the new paths.
      Existing downloads in the cluster bin directories remain available.
- [x] Review cluster tool and boot media paths, private RAM workspaces and
      BuildKit caches. Document [cache use and cleanup](../../runbooks/opentofu.md#local-download-cache).
- [x] Test cold, warm, corrupt and concurrent use, pin changes, size limits,
      symlinks and deletion. With chart requests blocked, Helm opened all
      16 links across four roots. All nine archives survived workspace cleanup.
- [x] Local CI passed with `CI_MOCK_SWAP=1 make ci` after the default run
      stopped at the Trust native swap preflight. Both hosted jobs passed on
      [PR #99](https://github.com/simlun-ai/homelab/pull/99).
- [x] On the operator laptop, `make -C clusters/trust tofu-workload-validate`
      passed twice. The first run installed both providers. The second reused
      Helm 3.3.0 and Kubernetes 3.5.0 from the Trust provider cache.
- [x] The operator reported 25/25 Trust and 34/34 Backup smoke checks
      passed. Both infrastructure and workload plans on each cluster
      reported zero changes.

## Outcome

Trust and Backup reuse verified archives across OpenTofu runs. The operator
observed a faster second Trust workload validation. All four live plans
confirmed that the cache change required no infrastructure updates.
