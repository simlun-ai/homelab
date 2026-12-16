# Reusable cluster administration sessions

## Goal

Start a local Bash or Zsh shell for one cluster with one YubiKey touch.
Reuse the cluster's administrator credentials for native tools and Make
targets for up to eight hours. Preserve existing authentication outside
the session. Start with Trust and Backup and share the implementation
with future clusters.

## Outcome and handoff

[PR #96](https://github.com/simlun-ai/homelab/pull/96) builds on the shared
client registry in [PR #95](https://github.com/simlun-ai/homelab/pull/95).
The operator verified concurrent [Trust](../../docs/installation/02-trust.md#open-an-admin-shell)
and [Backup](../../docs/installation/03-backup.md#open-an-admin-shell) sessions
on 2026-12-16. Both clusters issue eight-hour Kubernetes admin certificates.
The workstation issues eight-hour Talos clients. One YubiKey touch starts
a session for one cluster. Other wrapped secrets retain their own authorization.

The next step in [Backup and Garage](../doing/set-up-backup-and-garage.md#next-step)
is to compare the public Garage leaf certificate fingerprints on Trust and
Backup using each cluster's own shell. That comparison remains pending.

## Verification history

Trust and Backup share full configuration preview, no-reboot apply and
drift checks. Trust's rendered bundle includes the OS mirror and install
disk selectors. With the same disposable identity, the old and new Trust
generators produced identical configuration documents.

**One-hour rollout, 2026-12-16.** Both live previews showed only the
certificate lifetime change. Both nodes accepted it without a reboot,
and both live configurations matched the repository afterward.
[Trust](../../docs/installation/02-trust.md#reconcile-the-running-talos-configuration)
passed 25/25 smoke checks and
[Backup](../../docs/installation/03-backup.md#reconcile-the-running-talos-configuration)
passed 16/16, including fresh certificate expiry checks.

**Eight-hour policy, offline checks.** Both pinned Talos clients passed
strict metal validation. Comparing full configurations using the same
disposable credentials before and after the edit showed that only
`cluster.adminKubeconfig.certLifetime` changed from one to eight hours.
The 45 focused tests and local CI passed with the documented swap mock
for disposable rehearsals.

**Eight-hour rollout, 2026-12-16.** Both live previews showed only
`cluster.adminKubeconfig.certLifetime`. Each node accepted the change
without a reboot and its live configuration matched the repository afterward.
Trust passed 25/25 smoke checks and Backup passed 16/16. Both suites
verified that a newly issued Kubernetes admin certificate expires in eight hours.

**Talos clients, offline checks, 2026-12-16.** Native issuance exposed a
date-only check that rejected valid clients expiring the same day. The
verifier now checks the embedded certificate's UTC timestamps. All 45
focused tests and local CI passed with the documented swap mock, including
native issuance, reissuance and inspection using a disposable Trust identity.

**Shared clients, offline checks, 2026-12-16.** All 60 focused tests and
local CI passed. With disposable identities, mocked recovery and the swap
mock, both pinned Talos clients issued credentials for the expected context,
endpoint, node and admin role. Tests verified one recovery per kubeconfig
and rejection of a mismatched Backup UUID before fetching it.

**Session resolution, offline checks, 2026-12-16.** All 45 focused tests
and local CI passed with the documented swap mock for disposable inputs.
Both pinned Talos versions produced disposable clients that the resolver
reused alongside fixture kubeconfigs. Tests covered unsafe paths and
permissions, malformed clients, cluster mismatch, certificate expiry and
standalone recovery with ambient client paths. No live credentials were used.

**Interactive shells, offline checks, 2026-12-16.** All 27 focused tests
and local CI passed with the documented swap mock for disposable inputs.
Concurrent Bash and Zsh terminals used independent tmpfs workspaces and
the resolver accepted both client pairs. Tests checked the earlier expiry,
the expired prompt, Ctrl-C during a command, exit status and cleanup on
exit, SIGHUP, SIGTERM and failed startup. Both cluster Makefiles passed
offline shell checks with each shell. Disposable workstation profiles
verified normal history, aliases, prompt hooks, custom Zsh startup paths,
inherited environment and cluster selection despite conflicting defaults.
Only the two client files and session metadata remained in the workspace.
No live credentials were used.

**Helper integration, offline checks, 2026-12-16.** All 106 focused tests
and local CI passed with the documented swap mock for disposable inputs.
Tests covered session reuse, standalone recovery and hardware checks.
Both smoke suites use one fresh kubeconfig per run for the expiry check.
A simulated Trust OpenTofu plan reused the session kubeconfig and still
requested the state key and DNS token. Tests also checked independent
authorization for ZFS keys, OpenBao unseal and KMS.

**Live workstation checks, 2026-12-16.** Native `kubectl get nodes` and
`talosctl version` reached the intended cluster in both shells. Trust
passed 25/25 smoke checks in Zsh. Backup passed 16/16 in Bash and its
`kubectl` Make target returned `backup-cp1`. No additional touch was
needed for these commands.

With both sessions open, each cluster's `kubectl` Make target rejected
the other cluster's session during preflight. Neither error exposed
credentials or prompted for recovery. Exiting Backup removed its tmpfs
directory and left the parent shell without a session marker. Trust
remained usable. Standalone Backup access required a fresh YubiKey touch.

**Expiry coverage.** The existing [resolver tests](../../tests/test_talos_session.py)
accept a pair one second before the earlier certificate expires and reject
both clients at expiry, whichever certificate expires first. The existing
[shell tests](../../tests/test_admin_session.py) cover the expired prompt
in Bash and Zsh. The operator opted to rely on these checks. Live sessions
were not held open until expiry.

## Agreed design

- Use `make -C clusters/<cluster> admin-session`. The launcher starts a
  child shell with the operator's usual home and startup files, waits
  for it to exit and cleans up. No background supervisor, native command
  wrappers, idle timeout or renewal.
- Issue one eight-hour Talos `os:admin` client and fetch one eight-hour
  Kubernetes admin certificate at startup. The Kubernetes setting applies
  cluster-wide. Standalone commands use the same lifetimes and still
  recover a fresh client with a YubiKey touch for each operation.
- Prefix the normal prompt with the cluster and time until the earlier
  certificate expiry, for example `[backup,7h59m]` or `[backup,expired]`.
  Start a new session to reauthorize. Leave running commands alone.
- Use a separate verified tmpfs workspace per shell. Expose its path via
  `HOMELAB_ADMIN_SESSION`. Set `TALOSCONFIG`, `KUBECONFIG` and the pinned
  client path in the child environment only. Keep the parent shell intact.
- Resolve ordinary credentials centrally. Only an absent session marker
  selects existing YubiKey recovery. Reject expired, invalid and mismatched
  sessions. Keep other secret recovery independent.
- Follow the [session security policy](../../docs/security/security.md#interactive-admin-sessions)
  for workspace protection, cleanup and the limits of local logout.

## Plan

Pause for operator review between concrete steps. For each implementation
checkpoint, run local CI, stage the changes for review and wait for approval
before committing and pushing. Check hosted CI after each push.

### 1. Establish the foundation

- [x] Trace Talos and Kubernetes credential issuance, expiry and cleanup.
- [x] Share full configuration reconciliation and verify both generators.
- [x] Deploy and verify the initial one-hour policy on both clusters.

### 2. Finalize credential policy

- [x] Agree on the simplified design and document its security limits.
- [x] Set both public patches to eight hours and regenerate both bundles.
- [x] Update smoke checks and tests, including rejection of the old lifetime.
- [x] Compare complete configurations offline and run local CI.
- [x] Review the staged policy changes, commit, push and verify hosted CI.

### 3. Deploy eight-hour Kubernetes certificates

- [x] Preview Trust and review the field changes.
- [x] Apply Trust and verify live configuration and fresh expiry with smoke tests.
- [x] Preview Backup and review the field changes.
- [x] Apply Backup and verify live configuration and fresh expiry with smoke tests.
- [x] Record both results in the worklog, installation guides and security policy.

### 4. Share credential resolution

- [x] Use one eight-hour policy for Talos signing, verification and the
      Kubernetes expiry check. Test rejection of the old 24-hour lifetime.
- [x] Consolidate ordinary client acquisition behind the cluster registry.
- [x] Validate workspace location, ownership, file modes, cluster identity,
      certificate validity and expiry before reuse.
- [x] Test absent, expired, malformed and mismatched sessions. Verify ambient
      native configuration alone cannot trigger session reuse.

### 5. Launch the interactive shell

- [x] Add a shared Make target and launcher for Trust and Backup.
- [x] Verify tools and workspace safety, issue credentials and discard
      bootstrap secrets before starting the shell.
- [x] Keep the operator's home, environment, startup files and normal history
      settings. Prefix the Bash and Zsh prompts and select the pinned clients
      after startup. Store only client files and session metadata in tmpfs.
- [x] Test simultaneous sessions, parent-shell isolation and cleanup on
      normal exit, signals and startup failures.

### 6. Integrate existing helpers

- [x] Route ordinary kubectl, Talos, health and ZFS inspection through the
      shared resolver. Preserve hardware identity checks.
- [x] Reuse the Talos client in both smoke suites. Fetch a disposable fresh
      kubeconfig for the expiry check without replacing the session credentials.
- [x] Audit remaining cluster helpers. Keep full configuration generation,
      installation and recovery on their existing bootstrap authorization paths.
- [x] Verify OpenTofu reuses Kubernetes credentials while still requiring
      separate state key and provider secret authorization. Check the same
      separation for ZFS keys, OpenBao and KMS.

### 7. Verify operator workflows

- [x] Verify one-touch startup and repeated native and Make commands on Trust.
- [x] Repeat on Backup and cover both Bash and Zsh.
- [x] Verify simultaneous sessions, mismatch rejection and secret-free diagnostics.
- [x] Verify cleanup and ordinary YubiKey authentication outside the session.
- [x] Review existing automated expiry coverage and record its limits.

### 8. Document and hand off

- [x] Update installation guides, security policy, YubiKey catalogue and layout.
- [x] Document remaining independent prompts and manual cleanup after crashes.
- [x] Record results and limitations in the completed worklog for PR #96.
- [x] Hand off the pending leaf certificate comparison to Backup and Garage.
