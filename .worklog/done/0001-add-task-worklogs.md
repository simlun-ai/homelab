# Add task worklogs

Keep the current plan and results in the repository so work can resume from
another session or checkout. A single task may span several PRs.

## Plan

- Define the queued, active, and completed paths in AGENTS.md.
- Explain how the same worklog follows a task across PRs.
- Add the worklog directory to the repository layout.

## Outcome

AGENTS.md defines a single worklog per task. Queued tasks live in `todo/`.
Active logs live in `doing/` and stay unnumbered through intermediate PRs.
The final PR moves the log to a numbered filename in `done/`. The
repository layout links to those rules.

Task planning includes worklogs on active upstream branches, open PRs, and
local branches with unpublished work. This catches tasks that only exist
on a branch before a second log is created.

## Verification and follow-up

Checked the Markdown diff, the link from the layout, and all three
directories. The latest main had no completed worklogs, so this log uses
`0001`. The updated convention is ready for PR review.
