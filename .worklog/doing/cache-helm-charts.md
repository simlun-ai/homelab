# Cache Helm charts under a shared repository cache

Reuse verified public downloads across the [four OpenTofu roots](../../scripts/tofu_roots.py).
Trust and Backup stage 16 archives from nine distinct pins. OpenBao and its
restore release use the same archive under different local names.

## Plan and results

- [x] Add a disposable repository-root cache and exclude it from Git and Docker.
- [x] Verify HTTPS archives against committed checksums. Cache OCI manifests
      and chart layers by their own digest and verify the layer size.
      Bound reads and publish verified downloads atomically.
- [x] Stage verified bytes under each release's filename in the RAM workspace.
- [x] Scope provider downloads to `.cache/tofu-providers/<cluster>/`. A
      backend-free init with each cluster's committed provider requirements
      and lock file downloaded and executed both providers in the new paths.
      Existing downloads in the cluster bin directories remain available.
- [x] Review cluster tool and boot media paths, private RAM workspaces and
      BuildKit caches. Document [cache use and cleanup](../../runbooks/opentofu.md#local-download-cache).
- [x] Test cold, warm, corrupt and concurrent use, pin changes, size limits,
      symlinks and deletion. Stage all 16 real archive inputs twice in tmpfs.
      The warm pass completed with chart requests blocked.
- [x] Local CI passed with `CI_MOCK_SWAP=1 make ci` after the default run
      stopped at the Trust native swap preflight. Both jobs in
      [hosted CI](https://github.com/simlun-ai/homelab/actions/runs/50921848415)
      passed for the implementation on [draft PR #99](https://github.com/simlun-ai/homelab/pull/99).
- [ ] Verify the Trust and Backup smoke suites and zero changes in all four
      live OpenTofu plans from the operator workstation.

## Next step

Run the smoke suite and both plans in each cluster admin shell. The local
runner's swap preflight requires a workstation with verifiable paging
protection. Record the results before closing this log.
