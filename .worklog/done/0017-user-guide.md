# Find and use homelab services

Add a short user guide to [PR #98](https://github.com/simlun-ai/homelab/pull/98)
so readers can find each service and see what access they need.

- [x] Check the deployed endpoints and access methods for Trust and Backup.
- [x] Write the guide by cluster, distinguish planned clusters and link it
      from the README.
- [x] Require a user guide checklist item in future worklogs that affect
      user-facing services.
- [x] Check links, commands and sign-in instructions offline, run local
      CI and stage the documentation for review.

The [user guide](../../docs/user-guide.md) covers both Headlamp instances,
OpenBao, Zot and Garage. The [worklog instructions](../../AGENTS.md#keep-task-worklogs)
require a separate checkbox to keep the guide current. Long-term Garage
client access remains part of [backup planning](../todo/plan-other-backup-coverage.md).

All five endpoints match the network records, Helm configuration and smoke
checks. All three token commands match the runbooks and passed Zsh syntax
checks and Make dry runs. Local links and `CI_MOCK_SWAP=1 make ci` passed
(499 tests). No live sign-ins or credential requests ran.
