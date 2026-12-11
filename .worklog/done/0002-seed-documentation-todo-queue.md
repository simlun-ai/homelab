# Seed the worklog TODO queue

Review the homelab documentation for unfinished work. Queue each independent
next task and record the work it unlocks in the same log.

## Plan

- Inventory the documentation and collect unfinished milestones and decisions.
- Reconcile duplicates and older notes with the current runbooks.
- Write the parent TODOs, with links to the sources and expected follow-ups.

## Outcome

Reviewed 59 tracked Markdown documents across the repo, including the
installation roadmap, runbooks, security decisions, and experiment records.
Newer verification records took precedence over older pending notes.

Queued 12 parent tasks. Backup's KMS check carries the later Backup setup
and Garage verification. Pi's bootstrap carries central monitoring and
its collectors. Shared Piraeus design can start before either cluster is
online, while rollout and failure tests follow that design and each
cluster's bootstrap. Recovery, certificate, and UPS work use the same
dependency approach.

## Verification

Checked all queued filenames, parent and follow-up sections, and local
source links and headings. This change records the queue and leaves the
installation and operations documents in their existing roles.
