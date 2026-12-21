# Cache Helm charts under a shared repository cache

Reuse verified upstream charts across Trust and Backup and across
OpenTofu validation, plans and applies. The [four roots](../../../scripts/tofu_roots.py)
currently request 16 archives with nine distinct pins. OpenBao and its
restore release use the same archive under different local names.

## Next step

Introduce a Git-ignored `/.cache/` at the repository root for disposable
public downloads. Give each cache its own directory. Keep it out of the
Docker build context and make it safe to remove between runs.

## Expected follow-ups

- [ ] Share `.cache/helm/` by content digest. Verify every hit against
      the committed SHA-256 pin or the pinned OCI manifest and its chart
      layer. Fetch missing or corrupt entries, enforce size limits and
      publish verified downloads atomically.
- [ ] Have the [OpenTofu runner](../../../scripts/tofu.py) stage verified
      bytes under the expected filenames in its temporary RAM workspace.
      Keep repository charts, credentials and state out of the cache.
- [ ] Move `clusters/<cluster>/bin/tofu-provider-cache/` to
      `.cache/tofu-providers/<cluster>/` if existing installs can switch
      without disruption. Preserve cluster isolation, executable access
      and symlink checks. Leave existing downloads intact.
- [ ] Review other caches individually. Preserve cluster tool and boot
      media paths where callers depend on them. Keep private session
      caches in RAM and leave BuildKit-managed caches alone.
- [ ] Test empty, warm, corrupt and concurrent cache use, pin changes and
      deletion. Verify a warm run makes no chart requests. Document the
      layout and cleanup, run local CI, then verify both smoke suites and
      zero changes across all four OpenTofu plans.
