# Agent Instructions

These instructions apply to the entire homelab repository.

## Working in this repository

- Treat the current GitHub repository as the source of truth for the homelab. Read the relevant files before editing; do not rely solely on prior conversation or assumptions about the current state.
- Make focused, minimal changes that preserve existing content and conventions unless the user requests a broader reorganization.
- Revisit temporary migration safeguards after a successful deployment. Restore normal operating defaults once you verify that doing so is safe.
- Keep operator commands, workflows, and design patterns consistent across clusters wherever their requirements align. Reuse the established deployment tool and state layout when adding an existing component to another cluster. Use the same Make target names and arguments for equivalent operations.
- Share helpers and configuration where they serve multiple clusters. Make focused refactors across affected clusters as part of the current task when they improve consistency. Preserve cluster-specific requirements and verify the affected workflows.
- Support Debian and Ubuntu on operator workstations. Use `apt-get` for distribution packages.
- When a workflow needs a new local executable, add it to that scope's Make tooling installation and offline checks. Wire the check into the target that uses it and document the Make setup command in the runbook.
- If every file changed in a checkpoint ends in `.md`, skip local CI, including `make ci`. Still review the documentation and check affected links and anchors.
- For all other checkpoints, prefer running affected tests locally as you iterate. Run `make ci` from the repository root before presenting a checkpoint for local review when BuildKit is available. If the builder has swap disabled but still sees host swap in `/proc/swaps`, use `CI_MOCK_SWAP=1 make ci` as described in [CI instructions](ci/README.md).
- Whenever code or tests change which files they read, check the repository-root `.dockerignore` allowlist and the affected `ci/Dockerfile` stage as part of the change. Include each required public input, including configuration and fixtures read indirectly by helpers. Verify the affected checks in the filtered Docker build context. If Docker is unavailable, exercise the checks from a temporary checkout filtered by the allowlist and verify the hosted CI run after pushing.
- Omit CPU requests and limits from Kubernetes workloads by default. Add them only for a concrete workload requirement and document the reason.
- Before making any changes, present a brief implementation plan and wait for explicit operator approval. This applies to each subtask, refactor, documentation change and follow-up fix. Read-only investigation is permitted to prepare the plan. Approval to investigate does not authorize implementation.
- Once implementation and testing are complete, stage only the intended changes locally, summarize the test results and suggest a commit message that concisely describes the change. The message should help the operator understand the scope of the staged diff at a glance. Pause for review with `git diff --cached` and wait for separate, explicit approval of the staged changes before committing or pushing.
- If feedback calls for changes, repeat both approval steps for the revision. After an approved commit and push, report the commit and PR.
- Distinguish **planned**, **configured**, and **deployed** infrastructure. Do not present a proposed configuration as already running.
- Do not invent hardware details, network settings, installed versions, capacities, or deployment status. Mark unknown values explicitly when they affect safe operation or the accuracy of an inventory. Track the work to establish them in the owning worklog.

## Keep task worklogs

- Before planning tasks, fetch the upstream branches and review `.worklog/` on `main` and every active branch. Include upstream branches with unmerged work, open GitHub PR heads including drafts, and local branches with unpublished work. Compare worklogs and PR status to find branch-only tasks and reuse existing logs.
- Use the [work queue](.worklog/todo/) directories as the index. Put each unnumbered `<short-task-description>.md` in `1-planned/` for work we intend to do, `2-nice-to-have/` for optional improvements or `3-deferred/` for work we expect to postpone. Omit a separate README listing.
- To change priority, move the file between directories. When work starts, move it to `.worklog/doing/` on the current feature branch, keeping the same filename. Update relative links in the moved file and references in active documents whenever a worklog moves.
- For tasks that start immediately, create the log in `.worklog/doing/`. No separate commit or PR to `main` is required to start a task.
- When starting a worklog item, first draft an overall plan in the worklog before implementing it. Use a Markdown checkbox list of anticipated work for the whole task, including verification and handoff, at a level the operator can use to review direction and estimate what remains. Check off completed work and revise the plan as decisions and results change it.
- When a task adds, changes or retires a user-facing service, include a separate checkbox in its worklog to update [the user guide](docs/user-guide.md) and verify the service link and access instructions.
- Pause between concrete steps in an active worklog task. When the operator returns a result, summarize what passed, failed, or remains unverified, and give a brief plan for the next step. Wait for the operator's go-ahead before editing, coding, committing, or giving them commands for that next step.
- Open a draft PR after the first approved push for an active worklog task. Use the same PR for subsequent approved checkpoints.
- If every file changed in a push ends in `.md`, skip checking or waiting for GitHub Actions on the PR. After any other push, check GitHub Actions and continue independent work while hosted CI runs.
- Keep the goal, current plan, and next step in the active log. Update it as steps finish, plans change, or results affect what comes next. Write enough for someone to resume without the original session, and keep secrets out of the log.
- Use one worklog per task across branches and PRs. Commit the active log on the task branch for handoffs. When a task spans several PRs, keep the same unnumbered file in `.worklog/doing/` through intermediate PRs and link related PRs in it. For successive PRs, continue from the log on updated `main` after the previous PR merges. For overlapping PRs, coordinate log edits in one PR at a time.
- Record the outcome, verification, and any follow-ups in the active log. In the final commit before merging the task's last PR, move the log to `.worklog/done/NNNN-<short-task-description>.md`. Use the next four-digit number after the highest completed log in `.worklog/done/` on the latest `main`, starting at `0001`. Recheck the number before merging if other worklogs are closing in parallel.
- Treat `.worklog/done/` as an immutable historical archive. Never edit, rename or delete completed worklogs, including during refactors and documentation updates. Finalize each worklog before moving it into `done/`. Record subsequent work in a new worklog.

## Work with the operator

- When a step needs the operator workstation, physical hardware, or YubiKey touch, give the operator a copy/paste command and say where to run it. The operator runs it and pastes the output back.
- Format interactive commands for zsh. When the output is safe to share, send both streams to the terminal and clipboard using this pattern. The subshell preserves the command's failure status without changing the operator's shell options.

  ```zsh
  (
    set -o pipefail
    make -C clusters/backup smoke-test 2>&1 | tee /dev/stderr | pbcopy
  )
  ```

## Keep cluster smoke tests current

- When adding, changing, renaming or removing an operator-run smoke, system or integration test on a live system, update the [live test overview](runbooks/live-tests.md) in the same change. Keep the command, when to run it, required access, side effects, cleanup and runbook link current.
- Review smoke-test coverage for every affected cluster whenever you add, change, or remove a feature. Add or update practical checks in the same change, and remove checks that cover only retired features.
- Aim to cover every deployed feature in every cluster wherever a simple, read-only check can verify its current behavior. Use the [Trust smoke suite](clusters/trust/smoke-tests/) and its `smoke-test` Make target as a reference.

## Keep TLS certificate coverage current

- When adding, changing or retiring a TLS certificate or endpoint, review [`cert-ttl` coverage](runbooks/cert-ttl.md) for every affected cluster and UPS coordinator. Include platform-managed and imported certificates. Update the relevant live endpoint checks, tests and documentation in the same change.
- Rely on automatic discovery of cert-manager `Certificate` resources across all namespaces. Configure live endpoint checks separately to compare stored and served certificates.

## Keep documentation synchronized

**Cross-document consistency is a requirement of every change, not an optional cleanup.**

- Check all related documentation when changing any documented fact or structure. Update affected files together, even if the user mentions only one file.
- Track unfinished work, open decisions and outstanding verification as tasks or checklist items in the owning worklog. Reuse an existing log. Queue new work under `.worklog/todo/<priority>/` and keep active work in `.worklog/doing/`. Link from the worklog to the relevant documentation. Keep task status and reminders such as “remains pending” or “still needs verification” out of `docs/` and `runbooks/`.
- Keep cluster names, section ordering, node roles, storage layouts, disk quantities, hardware specifications, software components, and architecture consistent wherever they appear.
- In particular, `docs/inventory.md` and `docs/clusters.md` must use the same cluster hierarchy and ordering: **Trust**, **Backup**, **Pi**, **Metal**. These should be second-level headings (`##`) in both documents. Preserve matching names if clusters are added or renamed.
- When a component is added, removed, renamed, or its version changed, check both `docs/components.md` and the relevant cluster documentation. A catalog entry alone does not establish that the component is deployed.
- For a Talos release change, reconcile the cluster's `talos/release.json` reinstall record, `versions.yaml` tool and maintenance ISO pin, `toolchain.toml` client hashes, and committed ISO checksum where present. Check the component catalog and operational docs for the Talos version, bundled components, and version-specific upstream references. Keep deliberate pin differences documented and preserve dated verification records in the owning worklog.
- When hardware, disks, pools, or assignments change, update `docs/inventory.md` and any affected architectural descriptions in `docs/clusters.md`.
- Resolve contradictions rather than leaving documents with competing descriptions. If the correct value cannot be established, identify the discrepancy instead of guessing.

### Keep documentation maintainable

- **Describe current state.** Use `docs/` for current architecture, deployed configuration and established design decisions. Preserve operational limitations, prerequisites and safety warnings. Distinguish design from deployment and avoid implying that an untested procedure succeeded.
- **Keep history in the worklog.** Record implementation history, migration results and dated verification evidence in the active worklog. Preserve them in `.worklog/done/` on completion. Use `.archive/` for retired documents.
- **Document repeatable procedures.** Keep installation guides and runbooks focused on supported procedures for the current configuration. Maintain each procedure in one place and link to it from other guides. Keep essential instructions in the standalone emergency guide. Remove obsolete one-time migration steps.
- **Minimize version duplication.** Keep software versions in `docs/components.md` and authoritative configuration pins. Mention versions elsewhere only when they affect a procedure or compatibility requirement.
- **Avoid volatile test counts.** When stating that for example 17/17 tests should pass, prefer to simply write that all tests should pass.

## Documentation responsibilities

- `docs/user-guide.md` lists user-facing services by cluster. Include each service's purpose, link and authentication instructions. Mark planned clusters clearly.
- `docs/inventory.md`: Physical machines, cluster membership, hardware, network interfaces, disks, OS and storage layout, spares, shared equipment, and aggregate inventory counts.
- `docs/clusters.md`: Kubernetes cluster topology, dependencies, platform services, storage integration, backup and secrets architecture.
- `docs/network.md`: VLANs, IP allocations, Kubernetes networking, and gateway outage behavior.
- `docs/components.md`: Software/component catalog and versions, separated into **Infrastructure** and **Workloads**.
- `docs/layout.md` describes repository structure, configuration ownership, tooling scopes, automation boundaries, and links to detailed policies.
- `docs/installation/README.md` lists the installation order. Keep only the index and numbered first-install guides here. Each guide takes the operator from prerequisites through verification. Link shared procedures such as `runbooks/ups-coordinator-base-setup.md` at the point of use.
- `runbooks/README.md` indexes repeatable procedures for operation, maintenance, troubleshooting and recovery.
- `docs/security/security.md`: Authoritative core-secret/YubiKey foundation, golden-key custody, workstation secret handling, encryption intent, and security implementation decisions.
- `docs/security/yubikey.md` defines the security model, identifier and challenge format and record maintenance rules.
- `secrets/README.md` explains the public inventory. Keep wrapped record mappings in `secrets/manifest.json` and OpenBao declarations in `secrets/openbao/`. Use `make -C secrets list` to view the inventory. Do not duplicate it in Markdown.
- `secrets/yubikey.md` explains direct and OpenBao-mediated access, recovery dependencies and unresolved bootstrap decisions. Distinguish plans from configured and verified uses.
- Other `docs/security/*.md` topic files: Current controls and approved design decisions, indexed in `docs/security/security.md`. `encrypted-record-storage.md` owns ciphertext storage and coordinator deployment. Preserve established policy and catalogue ownership while developing them.
- `docs/backup-and-restore.md` describes backup architecture, independent recovery dependencies and restore requirements.
- `docs/emergency-recovery-guide.md`: Single-file non-secret recovery guide; keep it usable independently of other local documents once completed.
- `.archive/YYYY-MM-DD/`: Move useful historical documents here under the date of the move, preserving their repository-relative paths. Adjust relative links during the move and preserve the original text, commands and results. Exclude archived files from subsequent refactors and documentation updates. Keep all required procedures, helpers, manifests and inputs in the active tree. Installation, operation, testing and recovery must work without the archive.

Use a consistent vocabulary and capitalization for cluster names and components. Preserve precise ZFS pool names, disk models, capacities, redundancy schemes, and node assignments.

## Writing installation guides and runbooks

- Write the shortest supported procedure for someone starting today.
  Combine steps that can safely run together. Omit checks the next command
  already performs. Preserve independent verification and operator review.
- Keep one shared procedure for equivalent tasks across clusters. Give it
  a cluster-neutral filename and explain differences where they matter.
- Derive routine inputs from configuration or the live system. When every
  example repeats a safe value, consider an overridable default. Keep
  consequential choices, destructive actions and confirmations explicit.
- State the working directory, target host or cluster and required admin
  session. At each checkpoint, give copy/paste commands, identify operator
  inputs and explain what to expect and when to stop. Where practical,
  provide a readiness check with a timeout.
- For a fresh install, prefer one reviewed [OpenTofu](runbooks/opentofu.md)
  apply per state root. Explain any dependency that requires multiple applies.
  Run the appropriate smoke suite and require a repeat plan with zero
  changes before publishing state.

## Inventory and capacity rules

- Keep the inventory summary synchronized with the detailed entries whenever equipment changes: raw disk capacity, usable capacity after mirroring, spare-disk capacity and count, RAM, computer count, and disk count.
- Use **decimal disk units** (`1 TB = 1,000 GB`) as the inventory currently does.
- Compute mirror usable capacity from the smaller member of each mirrored pair; account separately for single-disk pools and other explicitly documented layouts.
- Exclude spare drives and cold-spare disks from the usable-capacity total as documented. Do not count additional Piraeus replication as physical mirror capacity, and do not silently change the inventory's counting assumptions.
- Keep OS disks, data disks, spare drives, cold spares, and external/legacy disks distinguishable.

## Architecture invariants to preserve

- **Trust** is the independent foundational cluster; other clusters depend on services it supplies. Keep bootstrap, OpenBao unseal, and OpenBao recovery credentials independent of OpenBao. Workloads that start after OpenBao may consume their credentials from it.
- Keep intended configuration details (for example Flannel versus Cilium, storage technology, and certificate distribution) aligned between cluster architecture and component documentation.
- Describe backups, security-sensitive configuration, and external dependencies accurately without committing actual credentials or secrets.
- Trust's OpenBao backup plan uses integrated Raft storage and scheduled online Raft snapshots uploaded to Cloudflare R2 by a job inside Trust. Preserve independently accessible unseal/recovery material and keep decrypted secrets and snapshots off workstation disk.
- Helpers must never commit plaintext secrets, golden-key material, HMAC responses, or derived keys, or explicitly write them to workstation disk, including temporary files, caches, and logs. Step 00 runs inside the offline level1vault live OS; level1vault owns environment and encrypted pass custody, while homelab-hsm owns generation and token setup. Authenticated `homelab-wrap-v1` credential records may be committed and persisted under `docs/security/encrypted-record-storage.md`; decrypted secret handling stays in process memory/streams, with verified OS encrypted paging allowed under the workstation swap policy in `docs/security/security.md`. Applications must still never explicitly write plaintext to disk. OpenBao snapshots remain excluded from workstation disk; encrypted persistence in cluster services and backups is allowed.
- All homelab secrets are rooted in the 20-byte golden key through direct derivation, HMAC-based wrapping, or OpenBao protected by wrapped unseal material. Four interchangeable HMAC-SHA1 challenge-response YubiKeys share that key/settings with touch required. Keep the tokens at separate locations. The golden key is held separately offline for replacement tokens and software recovery. Keep security implementation and custody decisions in `docs/security/security.md` and the identifier format and challenge construction in `docs/security/yubikey.md`. Never place actual key material or responses in documentation.
- All four Kubernetes clusters target Talos Linux. Each cluster owns its tool-version pins and `bin/` directory, selected through Makefiles; do not silently fall back to global tools.
- Manage Talos configuration through native cluster, role, and node patches. Use `make render` to commit one public bundle per node under `talos/rendered/` and `make check-rendered` to verify it. Use that bundle as the sole public patch input for generating, previewing, and applying the full machine configuration. Recover credentials and generate the complete configuration in memory. Reconcile live changes through the full configuration.
- All ZFS storage must be encrypted. For Talos system volumes, Trust uses
  the independent YubiKey-backed [bootstrap KMS](docs/security/security.md#trust-bootstrap-kms)
  on `ups-aux`. Backup uses OpenBao Transit through a Python gRPC
  [KMS adapter](docs/security/security.md#talos-kms-adapter) on Trust.
  Separate adapters for Pi and Metal are planned. Preserve the documented
  bootstrap, trusted-network, startup and recovery requirements.
- Non-Piraeus ZFS data disks and pools are prepared and repaired manually. Automatic provisioning must not wipe, format, recreate, or destroy them; OS and Piraeus preparation must stay within explicit disk assignments.
- After a UPS-triggered shutdown, recovery is manual: the operator starts systems one at a time. Preserve stay-off behavior after power restoration and disable Wake-on-LAN and other automatic wake sources where supported. Document hardware limitations rather than assuming support; do not introduce unattended power-on as a requirement. Trust services precede dependent clusters during startup.

## Wrapped-record repository boundary

- The golden key uses OTP HMAC-SHA1 slot 2 on all four YubiKeys, with touch required. Preserve slot 1; keep helpers, confirmations, tests, and upstream CLI examples consistent.

- `secrets/wrapped` is the private `simlun-ai/homelab-secrets` Git submodule; never commit ciphertext directly to the parent repository.
- Pin public code submodules only to commits on their upstream `main` branch after the corresponding PR is merged; never pin an unmerged feature-branch commit.
- `tools/homelab-hsm` is the separate `simlun-ai/homelab-hsm` code submodule. Its `homelab_secrets/` Python project owns shared record cryptography, token programming/verification, dependency pins, and the `homelab-hsm`, `homelab-wrap` and `homelab-unwrap` CLIs. Parent helpers import it; keep application-specific delivery in the parent. Standalone step 00 uses the separately imported HSM checkout. Preserve record-format compatibility when refactoring.
- Persist Certbot configuration, ACME account and TLS private keys and their archives solely on the coordinator as wrapped ciphertext. For ACME, only the [validated production certificate and chain](docs/security/encrypted-record-storage.md#production-public-certificate) may persist separately in plaintext. Keep both files out of Git. Lost state is explicitly recreated using the separately preserved Cloudflare token. Keep node KMS keys and Talos authority under their existing durable-record rules.
- Follow the [Certbot workspace policy](docs/security/coordinator-sessions.md#production-renewal-workspace) on `ups-aux`. Only the production TLS authorization may extend the lifetime of decrypted Certbot files and the Cloudflare token beyond one job. Use a dedicated root-only `noswap` tmpfs, clear it when that authorization ends and keep it independent of the one-hour KMS boot window.
- Keep the public manifest at `secrets/manifest.json`, with paths relative to `secrets/`; do not add checksums. Public SSH keys remain in the parent repository.
- Require an initialized private submodule before generating or recovering credentials. Code installation, token setup, and tests must work without the private records checkout.

## Before completing a change

1. Re-read the changed sections and the corresponding sections of related files.
2. Verify headings, names, quantities, storage topology, and references agree across documents.
   Check affected links, anchors, shell syntax and Make targets offline.
3. Recalculate affected inventory totals and check the assumptions stated alongside them.
4. Ensure no unrelated information was removed and no planned item was incorrectly labeled deployed.
5. For refactors intended to leave deployed systems unchanged, verify the
   affected smoke suites and OpenTofu plans with the operator. Expect zero
   changes. Investigate drift and never apply just to clear it.
6. Summarize the changes and any remaining uncertainties.
