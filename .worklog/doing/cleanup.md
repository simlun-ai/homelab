# Cleanup

Make the main coordinator, Trust and Backup easy to install again and
operate. Cut repeated instructions and obsolete steps aggressively while
keeping the running systems unchanged.

## Plan

- [x] Start this worklog on `codex/cleanup` from `main` at `995b61d`.
- [ ] Record a live baseline for the coordinator and both clusters.
- [ ] Move useful history, starting with `docs/experiments/trust/`, into
  `.archive/YYYY-MM-DD/` at the repository root. Use the move date and
  preserve the original paths beneath it. Update archive guidance, active
  links and tests. Leave completed worklogs untouched. Installation and
  recovery must work without the archive.
- [ ] Trim the installation index and runbooks to the steps needed today.
  Correct stale status claims and keep prerequisites, verification,
  failure recovery and genuinely outstanding work easy to find.
- [ ] Trace each installation sequence against the Make targets and
  OpenTofu roots. Replace repeated per-component instructions with one
  command per independent phase wherever possible. Keep real bootstrap
  dependencies, plan review, hardware touches and destructive confirmations
  explicit. Test first-install ordering separately from repeat runs.
- [ ] Consolidate duplicate helpers and remove unused tooling as each
  workflow is reviewed. Keep equivalent commands consistent across clusters.
- [ ] Repeat the full verification, record results and unresolved issues,
  and stage the final changes for review.

## Verification throughout

Before cleanup and after each relevant change, record the revision and
results here. Repeat the full set at handoff.

- Run `smoke-test` on Trust and Backup. Check `ups-aux` with the coordinator
  verification targets when its workflow is affected.
- Run `tofu-plan` and `tofu-workload-plan` on both clusters. Expect zero
  changes in all four roots. Investigate any differences before proceeding.
  Do not apply a plan to clear drift.
- Check affected links, tests, rendered configuration and smoke coverage.
  Run `make ci` before review. Record any untested install or recovery paths.

## Baseline

On 2026-12-20, local `CI_MOCK_SWAP=1 make ci` passed at `995b61d`.
The builder sees host swap, so the disposable tests used the swap mock.

## Next step

Collect the live baseline from the operator workstation. No live checks
or OpenTofu plans have been run for this task yet.
