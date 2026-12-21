# Cleanup

Make the main coordinator, Trust and Backup easy to install again and
operate. Cut repeated instructions and obsolete steps aggressively while
keeping the running systems unchanged.

## Plan

- [x] Start this worklog on `codex/cleanup` from `main` at `995b61d`.
- [x] Record a live baseline for the coordinator and both clusters.
- [x] Archive the Trust experiments, update links and tests, and check
  that installation and recovery are independent of the archive.
- [x] Split Trust and Backup smoke checks by installation phase.
  - [x] Add `smoke-test-infrastructure` and `smoke-test-workload` to both
    clusters. Keep `smoke-test` running both in one session with one result.
  - [x] Verify offline that every existing check runs exactly once in the
    full suite, each phase runs independently and failures propagate.
  - [x] Update the runbooks, run CI and stage the change for review.
  - [x] Verify all three targets and both OpenTofu plans per cluster on
    the operator workstation after the approved push.
- [x] Consolidate the six Backup infrastructure installs into one procedure.
  Keep key setup, plan review, verification, publication and failure recovery.
  Archive rollout results and check links, Make targets and CI.
- [x] Consolidate Garage and Headlamp deployment in the Backup workload root.
  Order Trust publication, reader grants and Garage secrets before the apply.
  Keep storage recovery and functional checks. Archive rollout history and
  verify the procedure, links and CI.
- [x] Simplify Backup Talos installation and storage setup. Separate rebuilds
  using the existing mirror from first commissioning. Archive the original
  ZFS upgrade and rollout results. Check the installer, commands, links and CI.
- [x] Consolidate Trust LocalPV, cert-manager, MetalLB and Metrics Server
  into one infrastructure apply. Preserve Cloudflare enrollment, DNS-01
  verification and storage recovery. Archive rollout history and check
  the root, commands, links and CI.
- [x] Consolidate the Trust workload deployment guides. Distinguish normal
  updates, first initialization and production recovery. Keep unseal, secret
  provisioning, image dependencies and backup checks explicit. Archive
  incremental rollout records and verify the root, commands, links and CI.
- [x] Simplify Trust Talos and boot media instructions. Separate first
  commissioning from reusing the encrypted ZFS mirror. Preserve KMS, RAID
  repair and OpenBao restore ordering. Archive historical results and
  verify the install configuration, commands, links and CI.
- [x] Simplify the main coordinator runbook. Separate routine TLS and
  boot authorization from staging, enrollment and recovery drills. Archive
  rollout results, keep certificate renewal work visible and check the
  documented commands, links and CI.
- [x] Simplify the shared UPS coordinator base setup. Separate routine
  maintenance from imaging and first SSH access. Combine bootstrap and
  hardening where possible. Keep initial sudo, manual reboot, access and
  credential recovery explicit. Check the commands, links and CI.
- [x] Simplify the installation index. Keep the installation order,
  verified status and open work. Link to the consolidated runbooks,
  archive completed milestones and check the links and archived text.
- [x] Trace fresh installations, updates and recovery against the Make
  targets and four OpenTofu roots. Check dependencies and smoke coverage.
- [x] Outline how Garage could reuse the original datasets after losing
  Kubernetes state. Keep the untested recovery path separate from setup.
- [x] Reuse the Trust installer address and UUID check for KMS enrollment.
  Document the maintenance IP check before enrollment and test it offline.
- [x] Consolidate operator workstation setup for the coordinator, Trust
  and Backup. Reuse admin sessions and remove redundant OpenBao checks
  and standalone validation before routine OpenTofu plans. Keep smoke
  checks, human review and post-apply checks. Test the shorter workflows.
- [x] Consolidate duplicate helpers and remove unused tooling as each
  workflow is reviewed. Keep equivalent commands consistent across clusters.
  - [x] Remove the unused Trust ZFS wrappers. Check the shared entry points
    and records for both clusters, then run local CI.
  - [x] Simplify the Trust Talos credential wrappers. Preserve the `trust`
    admin context and the native test's `trust-rehearsal` context.
  - [x] Share tool installation targets between Trust and Backup. Keep
    each cluster's version pins, binary directory and offline checks.
  - [x] Share boot media targets between Trust and Backup. Preserve the
    ARM64 and AMD64 schematics, ISO verification and disk write safeguards.
- [x] Repeat the full verification, record results and unresolved issues,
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
  The operator waived GitHub Actions checks for documentation-only pushes.

## Baseline on 2026-12-20

Local `CI_MOCK_SWAP=1 make ci` passed at `995b61d`.
The builder sees host swap, so the disposable tests used the swap mock.

The operator verified the running systems before cleanup. The workstation
revision was not reported.

- `ups-aux` passed all seven Ansible checks with zero changes after the
  operator loaded the SSH key. KMS was locked and TLS active on
  `10.10.0.5:443`. The certificate expires on 2027-02-08.
- Trust passed 25/25 smoke checks. Backup passed 34/34. Both clusters
  reported no changes in both infrastructure and workload OpenTofu plans.

## Trust archive on 2026-12-20

Moved all seven [Trust experiment files](../../.archive/2026-12-20/docs/experiments/trust/README.md)
under the move date. Comparing them with `e44bb47` confirmed that only
69 relative link destinations changed. The active runbooks now own the
Backup boot checks and troubleshooting. The coordinator checklist records
verified authorization and expiry separately from outstanding recovery tests.

- Local `CI_MOCK_SWAP=1 make ci` passed all 486 tests, including the
  archive exclusion check. No runtime inputs or smoke checks changed.
- Local Markdown links and anchors passed in active and archived files.
  Completed worklogs remain unchanged. The old restore link in `0006`
  now points to a moved file. See the [archived restore results](../../.archive/2026-12-20/docs/experiments/trust/openbao-restore.md#4-restore-and-validate-production-openbao).
  The link from `0003` to the former active Backup worklog was already stale.
- No installation, recovery or runtime code references the archive.
  No live checks, plans or recovery drills were repeated for this move.

Pushed `2a20737` in [draft PR #98](https://github.com/simlun-ai/homelab/pull/98).
Both GitHub Actions runs passed.

## Smoke suites on 2026-12-20

The [shared targets](../../clusters/common/smoke.mk) run one suite or both
in the same process. Infrastructure checks require the complete infrastructure
root. Earlier Backup storage checks use `install-status` and `zfs-status`.

| Cluster | Infrastructure | Workload | Combined |
| --- | ---: | ---: | ---: |
| [Trust](../../docs/installation/02-trust.md#smoke-test-the-running-installation) | 14/14 | 11/11 | 25/25 |
| [Backup](../../docs/installation/03-backup.md#smoke-test-the-running-installation) | 17/17 | 17/17 | 34/34 |

ESO follows its owning root. Backup's viewer metrics check needs Headlamp.
Trust's workload suite requires recent scheduled backup and restore Jobs.

Offline verification against `2a20737` confirmed unchanged check bodies
and output labels. With simulated clients, each combined run used one session,
ran every check once and printed one summary. Regression tests cover failures
in both suites. Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests.

Both GitHub Actions runs passed for `311a661` in draft PR #98. After the
push the operator reported the live results above and zero changes in all
four OpenTofu plans. The workstation revision was not printed.

## Backup infrastructure on 2026-12-20

The [Backup procedure](../../docs/installation/03-backup.md#deploy-backup-infrastructure)
now covers all six components in one apply. It retains key enrollment,
plan review, infrastructure checks, encrypted state publication and recovery,
including the MetalLB webhook retry. The OpenBao reader grants must be
ready before the workload apply. All nine paragraphs of [archived rollout
results](../../.archive/2026-12-20/docs/installation/03-backup.md) match
`311a661` verbatim.

- Offline OpenTofu validation passed with the locked providers and backend
  disabled. The root defines five namespaces, seven Helm releases and one
  StorageClass. Checked the dependencies for MetalLB, Traefik, LocalPV and
  Metrics Server and dry-ran all nine documented Make targets.
- Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests. Active and archived
  Markdown links passed. The two existing stale links in completed
  worklogs remain unchanged.
- Only Markdown changed. No live operations were repeated. The original
  installation was incremental. A combined fresh install, state recovery
  and live PVC resize were not exercised in this step.

Both GitHub Actions runs passed for `b1bda35` in draft PR #98.

## Backup workloads on 2026-12-20

The [workload procedure](../../docs/installation/03-backup.md#prepare-the-backup-workload-root)
puts DNS, the Backup issuer, Trust reader grants, both certificate publishers
and Garage secrets before one Backup apply. Publish Backup state once after
checking both applications. Trust keeps its own state. The live Garage node
ID and volume bindings remain in the runbook. The [workload rollout excerpts](../../.archive/2026-12-20/docs/installation/03-backup-workloads.md)
use a separate filename to preserve the same-day infrastructure archive.
All 21 excerpts match `b1bda35` apart from link destinations.

- Both workload roots validated offline with locked providers and the
  backend disabled. Checked both generated publishers, all three readers
  and Backup's eight resources, including the two protected claims.
- All 16 shell blocks passed Zsh and Bash syntax checks. Make dry runs
  covered 24 scoped targets. In both shells the certificate comparison
  accepted matching public certificates and failed for missing, mismatched
  or untrusted certificates with simulated endpoints.
- Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests. Active and archived
  links passed. The two existing stale links in completed worklogs remain.
- Only Markdown changed. No live plans, smoke tests, fresh installation
  or recovery drills were run for this edit.

Both GitHub Actions runs passed for `d032f14` in draft PR #98.

## Backup Talos and storage on 2026-12-20

The [Backup runbook](../../docs/installation/03-backup.md) separates
an intact boot, an OS rebuild with the original encrypted mirror and
first commissioning. The old ZFS upgrade and [installation results](../../.archive/2026-12-20/docs/installation/03-backup-talos-storage.md)
are archived. The installed v1.14.8 image already includes ZFS. The
maintenance ISO has a separate schematic. Disk wiping is isolated from
both recovery and blank-disk setup.

- `make -C clusters/backup validate check-kubectl` passed. Checked the
  installer and ISO pins, rendered ZFS module, both KMS volume settings
  and disk identities. No hardware assignments or capacities changed.
- Dry-ran 27 Make targets and checked 21 shell blocks with Zsh and Bash.
  The simulated USB prompt rejected blank input and EOF. The rebuild path
  contains no ZFS enrollment, disk wipe or pool creation. The infrastructure
  and workload procedures are unchanged from `d032f14`.
- Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests. The 24 archived
  blocks match the original text apart from link destinations. Active
  and archived links passed. The two stale completed-worklog links remain.
- Only Markdown changed. No live checks, plans or disk operations were
  run. The proposed reinstall sequence keeps both Seagates disconnected
  until the original key is back on encrypted `EPHEMERAL`. Direct install
  with this image and recovery of the existing mirror remain untested.

Both GitHub Actions runs passed for `f79956c` in draft PR #98.

## Trust infrastructure on 2026-12-20

The [Trust infrastructure runbook](../../runbooks/trust-opentofu-bootstrap.md)
covers all four components in one apply. Both installation and recovery
use it. Keep the staging DNS-01 test, MetalLB pool inspection and disposable
storage tests alongside the read-only infrastructure checks. Eight rollout
sections for [LocalPV](../../.archive/2026-12-20/runbooks/trust-opentofu-bootstrap.md),
[cert-manager](../../.archive/2026-12-20/docs/installation/trust-cert-manager.md),
[MetalLB](../../.archive/2026-12-20/docs/installation/trust-metallb.md) and
[Metrics Server](../../.archive/2026-12-20/docs/installation/trust-headlamp.md)
match `f79956c` apart from link destinations.

- Offline OpenTofu validation passed with the locked providers and backend
  disabled. Checked all 12 resources and the release dependencies, storage
  policies, ACME names, MetalLB pool and Metrics Server TLS settings.
- Dry-ran 12 Make targets. Eleven command blocks passed Zsh and Bash syntax
  checks. Eight simulated DNS-01 cases passed in each shell, including
  creation failure, timeout and cleanup failure.
- Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests. Active and archived
  links passed. The two stale links in completed worklogs remain unchanged.
- Only Markdown changed. No live smoke tests, plans, issuance, storage
  drills, fresh installation or recovery were run for this edit.

Both GitHub Actions runs passed for `d8777a3` in draft PR #98.

## Trust workloads on 2026-12-20

The [Trust workload runbook](../../docs/installation/trust-openbao.md)
replaces seven incremental deployment sequences with one plan, apply and
state publication. Backup uses the same procedure for its two Trust
publishers. [Production recovery](../../runbooks/trust-openbao-restore.md)
still registers Zot before apply and suspends the schedules immediately
afterwards. The commands for suspension, import, original-share unseal,
verification and resumption are unchanged.

- Both workload roots validated offline with locked providers and the
  backend disabled. Verified Trust's seven namespaces and nine releases,
  listeners, storage, schedules, both publishers and three Backup readers.
  Public inventory validation passed for 22 wrapped records and seven
  OpenBao declarations.
- Dry-ran 35 Make targets and checked 49 shell blocks. Zsh and Bash each
  passed 31 simulated command sequences. Pinned kubectl passed all five
  new verification examples against a simulated Kubernetes API in both shells.
- The [archive](../../.archive/2026-12-20/docs/installation/) preserves 18
  sections in eight files from `d8777a3` apart from link destinations.
  `trust-headlamp-workloads.md` keeps the same-day Metrics Server archive
  intact. Active and archived links passed. Two stale links in completed
  worklogs remain unchanged.
- Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests. Only Markdown changed.
  No live plans, smoke tests, first installation or restore were run.

Both GitHub Actions runs passed for `61945dc` in draft PR #98.

## Trust Talos and ZFS on 2026-12-20

The [Pi checklist](../../docs/installation/02-trust.md#trust-pi-rebuild-checklist)
separates normal boot, single-member repair and reinstall. The
[OpenBao restore](../../runbooks/trust-openbao-restore.md) verifies the
snapshot and retained claims before shutdown. Reinstall with the data
SSDs disconnected, deliver the original key, then verify automatic import
and unlock before registering Zot. Firmware replacement and first pool
creation have separate procedures.

Replaced two incompatible Talos helper calls with the ZFS report and
authenticated `talosctl` commands for pool properties and the pinned
Backup KMS image pull. Kept RAID repair, claim registration, workload
deployment, schedule holds, import, unseal and resumption in order.

- `make -C clusters/trust validate check-kubectl` passed. Checked both
  image schematics, early networking, node UUID, disk assignments, KMS
  volumes and the ZFS extension against the committed configuration.
- Dry-ran 32 Make targets. All 47 shell blocks parsed in Zsh and Bash.
  Each shell passed 23 simulated media cases and 16 workstation recovery
  cases. Checked the debug and image pull arguments against the pins.
- Nine [historical sections](../../.archive/2026-12-20/docs/installation/02-trust.md)
  match `61945dc` apart from link destinations. Active and archived links
  passed. The two stale links in completed worklogs remain unchanged.
- Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests. Only Markdown changed.
  No live smoke tests, OpenTofu plans, media writes, boot or restore drills
  were run for this edit.

Both GitHub Actions runs passed for `5b693c3` in draft PR #98.

## Main coordinator on 2026-12-20

The [startup procedure](../../docs/installation/01-main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
checks hardening and status first. With TLS disabled and KMS locked, one
Make invocation recovers production state, authorizes TLS and verifies
the listener. Installation, first enrollment, certificate replacement
and disruptive drills are separate. The SSH loading example no longer
bootstraps the host. The recovery notes distinguish private workstation
records from coordinator-local Certbot state.

The [first enrollment helper](../../scripts/trust_kms_node_operator.py)
still queried the old discovery address `10.10.0.246` during this review.
The Trust ISO used `10.10.0.10`. The December 21 change below resolves this.
Existing boots and rebuilds use the original wrapped key. Scheduled
renewal, reload and independent recovery drills remain open.

- Dry-ran 19 Make targets and checked the registration, record paths,
  ACME profiles, playbook host limits and firewall scope. All 22 shell
  blocks parsed in Zsh and Bash. Each shell passed 21 simulated Make
  cases and 13 two-window probe cases. Explicit exits ensure the lock
  attempt runs after command failures and lost acknowledgments in Zsh.
- Ten [coordinator](../../.archive/2026-12-20/docs/installation/01-main-coordinator.md)
  and [ACME](../../.archive/2026-12-20/docs/installation/trust-kms-cloudflare.md)
  excerpts match `5b693c3` apart from link destinations. Active and archived
  links passed. The two stale links in completed worklogs remain unchanged.
- Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests, Ansible inventory,
  syntax and lint. Only Markdown changed. No live coordinator operations,
  issuance, smoke tests or OpenTofu plans were run.

Both GitHub Actions runs passed for `7885ae3` in draft PR #98.

## Shared UPS base setup on 2026-12-21

The [base runbook](../../runbooks/ups-coordinator-base-setup.md) separates
routine checks and updates from imaging and first SSH access. With
passwordless sudo, `apply` runs bootstrap and hardening in order. Only
initial bootstrap accepts a sudo password prompt. Both plays reconnect
and check access. Keep the manual reboot when required and check active
hardening before delivering credentials.

The SSH and password guides put reuse and recovery first. The shared
key and three wrapped passwords already exist. Only `ups-aux` has verified
access and console login. The four UPS guides went from 3,505 to 2,318
words. The dated verification results remain in the guides.

- Dry-ran 18 Make targets and checked nine SSH configurations offline.
  All 19 shell blocks parsed in Zsh and Bash. Each shell passed 71
  simulated Make cases and six workstation setup cases, including host
  selection, missing keys and failure handling.
- Active and archived links passed. The two stale links in completed
  worklogs remain unchanged.
- Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests, Ansible inventory,
  syntax and lint. Only Markdown changed. No live coordinator operations,
  smoke tests or OpenTofu plans were run for this edit.

Pushed `9608ede` to draft PR #98.

## Installation index on 2026-12-21

The [index](../../docs/installation/README.md) now links directly to the
four installation steps and the Trust and Backup recovery procedures.
The [TODO list](../../docs/installation/README.md#main-todo-list) separates
work on installed systems from the planned Pi and Metal deployments.
The index went from 773 to 338 words.

- The [archived table and nine completed milestones](../../.archive/2026-12-21/docs/installation/README.md)
  match `9608ede` after adjusting 26 relative links. All 35 links in the
  current index stay in the active tree. Active and archived links passed.
  The two stale links in completed worklogs remain unchanged.
- Checked the installation order and smoke counts against the runbooks.
  Local `CI_MOCK_SWAP=1 make ci` passed all 490 tests. Only Markdown changed.
  The index reports the 2026-12-20 smoke tests and four unchanged plans.
  No live operations were repeated.

Pushed `d5f4dbb` to draft PR #98.

## Installation review on 2026-12-21

Dry-ran 141 distinct Make targets from 22 guides. Checked the dependency
order, state key mappings and expected resource counts for Trust (12
infrastructure, 16 workload) and Backup (13 infrastructure, 8 workload).
The smoke suites match the documented splits. The operator accepts
failures from undeployed components during installation. Leave the smoke
commands unchanged.

## Garage recovery and Trust enrollment on 2026-12-21

The [Garage recovery overview](../../docs/installation/03-backup.md#recover-garage-bindings)
assumes the original mirror survives. Keep Garage stopped until both claims
bind to the original datasets and the workload plan agrees. This remains
untested. No recovery commands were added.

[First KMS enrollment](../../docs/installation/01-main-coordinator.md#first-enrollment-only)
now calls the installer’s maintenance UUID check before generating the key.
Both paths use `10.10.0.10`. The [Trust guide](../../docs/installation/02-trust.md)
calls out the old DHCP address before installation.

- The new test reproduced the old address before the fix. All 11 focused
  tests passed afterwards, including rejection of a wrong UUID before key
  generation and refusal to contact the Pi when a record already exists.
- Checked both image schematics, rendered network, upgrade profile and
  retained Garage volume identities. Active and archived links passed.
  The two stale links in completed worklogs remain unchanged.
- Local `CI_MOCK_SWAP=1 make ci` passed all 493 tests. No live enrollment,
  restore, smoke tests or OpenTofu plans were run.

## Shorter installation commands on 2026-12-21

[`make workstation-tools`](../../README.md#workstation-setup) sets up Python
once through the secrets installer. It includes the isolated KMS and Ansible
environments, coordinator checks and both clusters' pinned clients. Private
records remain a separate checkout.

Reuse one admin terminal per cluster. Trust's unseal and ESO bootstrap
helpers already verify the result. Keep the initial reader preview and
the independent restore checks. All four deployment paths now go straight
to plan, with review before apply and a zero-change plan before publication.
Standalone validation remains available.

- Local `CI_MOCK_SWAP=1 make ci` passed all 494 tests. Stub installers
  confirmed setup order and that each failed stage stops the sequence.
- Simulated initial plans requested 16 chart downloads across four roots,
  down from 32 with separate validation. Mocked OpenBao checks covered
  unseal, read-only preview and rejection of incorrect grant readback.
- Dry-ran 134 Make targets. All 136 shell blocks in the changed guides
  passed Bash and Zsh syntax checks. Smoke commands are unchanged.
- No live installs, smoke tests, OpenTofu plans or recovery drills ran.

## Helper review on 2026-12-21

Both hosted workflows passed for `77cb014` on [draft PR #98](https://github.com/simlun-ai/homelab/pull/98).
The [ZFS targets](../../clusters/common/zfs.mk) and [Trust recovery guide](../../docs/installation/02-trust.md#recover-trust-data-on-the-workstation)
already use the shared helpers. Removed the two Trust compatibility scripts
and their implicit scope. The integration test checks each cluster's record
path and key ID against the public manifest.

- Dry-ran and simulated enrollment, verification and installation for
  Trust and Backup. Both record paths and key IDs match the previous
  revision. Missing and invalid scopes fail before credential access.
- Local `CI_MOCK_SWAP=1 make ci` passed all 494 tests. No live key
  operations, cluster checks or OpenTofu plans ran.

## Trust Talos credentials on 2026-12-21

Both hosted workflows passed for the ZFS cleanup at `d9632a0`.
The Trust admin command and native test now use the shared Talos authority
and credential helpers directly. Removed both forwarding modules and their
CI copies. Administration still targets `trust` at `10.10.0.10`. The native
test explicitly selects `trust-rehearsal` for disposable client issuance.

- All 28 focused tests and six Trust admin command dry runs passed.
- Local `CI_MOCK_SWAP=1 make ci` passed all 494 tests and the native Talos
  rehearsal, including repeated recovery, eight-hour client issuance and
  inspection. No live operations, smoke tests or OpenTofu plans ran.

## Shared cluster tools on 2026-12-21

Both hosted workflows passed for the credential cleanup at `b73b8d8`.
Trust and Backup now use [shared Make targets](../../clusters/common/tools.mk)
to install both clients in one invocation. Removed the Trust wrapper.
Trust checks both clients with `check-tools`. Backup keeps `check-kubectl`
separate. Combined checks verify each binary once.

- Compared 134 Make targets before and after. The selected tools, scopes
  and operation order match. Offline checks verified the local binaries,
  including Trust's Talos v1.14.6 and Backup's v1.14.8 pins.
- Both clusters rejected missing binaries, changed contents and incorrect
  source receipts in isolated tests. Local `CI_MOCK_SWAP=1 make ci` passed
  all 495 tests. No live smoke tests or OpenTofu plans ran.

## Shared boot media on 2026-12-21

The operator confirmed the hosted build passed on rerun for `2da15c7`.
Trust and Backup now share [four boot media targets](../../clusters/common/boot-media.mk).
Trust keeps its ARM64 early-network ISO and Backup its AMD64 maintenance ISO.

- Compared all 134 Make targets with `2da15c7`. Command arguments and
  missing-input checks matched. Local `CI_MOCK_SWAP=1 make ci` passed
  all 497 tests.
- Simulated downloads and USB writes for both clusters. Checksum failures,
  non-USB disks, partitions, mounted filesystems and failed read-back all
  stopped the operation. No physical writes, live smoke tests or OpenTofu
  plans ran.

## Final verification on 2026-12-21

The operator verified the running systems at `6ec9aab` on
[PR #98](https://github.com/simlun-ai/homelab/pull/98). Both hosted
workflows passed. Local `CI_MOCK_SWAP=1 make ci` passed all 497 tests.

- `ups-aux` passed all seven hardening checks with zero changes. TLS was
  active and the certificate chain and hostname verified. Both Seal and
  Unseal confirmed that KMS was locked.
- Trust initially passed only the five LAN probes from an expired Backup
  admin session. All 25 checks passed from a regular terminal, including
  the latest scheduled OpenBao backup and isolated restore.
- Backup passed all 34 checks. All four OpenTofu plans reported no changes
  across the infrastructure and workload roots of both clusters.

The cleanup did not include fresh installations or live disaster recovery
drills. Garage recovery from the original datasets remains untested.
