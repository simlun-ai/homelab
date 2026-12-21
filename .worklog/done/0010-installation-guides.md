# Installation guides

Continue the [cleanup](../done/0007-cleanup.md) on
[PR #98](https://github.com/simlun-ai/homelab/pull/98). An operator should
be able to follow the four installations in order from a clean start.

- [x] Keep an index and four numbered guides with prerequisites, actions,
      safety checks and verification in reading order.
- [x] Separate operation and recovery into runbooks, design into docs,
      historical results into the dated archive and pending work into the queue.
- [x] Update navigation and references together. Check links, command examples,
      coverage and local CI before staging for review.

## Outcome

The [installation index](../../docs/installation/README.md) leads through
offline setup, the main coordinator, Trust and Backup. Each cluster guide
includes one reviewed apply per root, scoped smoke tests and a repeat plan
before state publication. The [operator index](../../runbooks/README.md)
links to normal startup, maintenance and recovery. The [Garage bindings](../../runbooks/backup-recovery.md#original-garage-bindings)
remain available independently of archived results.

## Verification on 2026-12-21

Local `CI_MOCK_SWAP=1 make ci` passed all 497 tests. Offline validation
passed for 22 wrapped records and seven OpenBao declarations. Checked
186 shell examples for syntax, 124 scoped Make targets against their
Makefiles and all active local Markdown links and anchors. The 11 new
archive copies preserve the source text apart from link destinations.

Older archives and completed logs remain unchanged. For the 47 links
there to moved Trust topics, replace `docs/installation/` with `runbooks/`.
All 47 destinations and fragments resolve there. The
[previous revision](https://github.com/simlun-ai/homelab/tree/201b94f2199c31faaab5b91a2d2616243f1a0507/docs/installation)
also retains the original layout. Two unrelated stale links predate this change.

No live operations ran. The earlier smoke and plan results cover deployed
systems. [A clean installation](../todo/verify-first-install.md) and
[Backup recovery with retained data](../todo/prepare-independent-recovery.md)
still need separate trials.
