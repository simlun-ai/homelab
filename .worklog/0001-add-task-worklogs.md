# Add task worklogs

Keep the current plan and results in the repository so work can resume from
another session or checkout. A single task may span several PRs.

## Plan

- Define the active and completed filenames in AGENTS.md.
- Explain how the same worklog follows a task across PRs.
- Add the worklog directory to the repository layout.

## Outcome

AGENTS.md defines a single worklog per task. The log stays unnumbered
through intermediate PRs and moves to its numbered filename in the final
PR. The repository layout links to those rules.

## Verification and follow-up

Checked the Markdown diff and the link from the layout. The latest main
had no completed worklogs, so this log uses 0001. The convention is ready
for PR review.
