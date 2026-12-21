# Public secret inventory guide

Keep the [repository layout](../../docs/layout.md) focused on ownership and
put the inventory reference beside the files it describes. This follows
[cleanup](0007-cleanup.md) on [PR #98](https://github.com/simlun-ai/homelab/pull/98).

- [x] Move the inventory, declaration and consumer guidance to
  [the secrets guide](../../secrets/README.md).
- [x] Update the layout, CI and installation links and remove repeated guidance.
- [x] Check the examples, links and public inventory, run local CI and stage
  the documentation for review.

## Verification on 2026-12-21

The four examples match their declarations and the Garage references match
the template and reader grant. Offline validation and both inventory views
confirmed 22 wrapped records and seven OpenBao declarations. Local
`CI_MOCK_SWAP=1 make ci` passed all 497 tests.

Active and archived links passed. The layout retains an anchor for worklog
`0004`. The two existing stale links in `0003` and `0006` remain unchanged.
No live operations ran.
