# Reusable cluster administration sessions

## Goal

Start a local shell for one cluster with one YubiKey touch. Let the operator
run repeated Kubernetes and Talos commands while working, with automatic
credential renewal inside a bounded session. Start with Trust and Backup
and use the same interface for future clusters.

## Status and next step

Garage work is paused after Backup reported 15/15 smoke
checks. Resume with the Trust and Backup leaf certificate comparison in
[the Garage worklog](set-up-backup-and-garage.md) after this task.

[PR #96](https://github.com/simlun-ai/homelab/pull/96) builds on the shared
client registry in [PR #95](https://github.com/simlun-ai/homelab/pull/95).
Both clusters now issue [one-hour Kubernetes admin certificates](../../docs/security/security.md#kubernetes-admin-certificates).

**Verified on 2026-12-16.** Each live preview showed only
`cluster.adminKubeconfig.certLifetime`. Both nodes accepted the change
without a reboot. Both live configurations matched the repository afterward.
The [Trust](../../docs/installation/02-trust.md#reconcile-the-running-talos-configuration)
and [Backup](../../docs/installation/03-backup.md#reconcile-the-running-talos-configuration)
smoke suites passed 25/25 and 16/16 checks respectively, including the
expiry check on a freshly issued certificate in each cluster.

Next, review the session security design with the operator before
implementing the shell or automatic renewal.

## Configuration checks

Trust and Backup now use the same `config-preview` and `config-apply`
workflow for the full machine configuration. Trust's rendered bundle
includes the OS mirror and install disk selectors. With the same disposable
identity, the old and new Trust generators produced identical configuration
documents. Both clusters passed strict validation. Offline comparisons
with configurations generated without the lifetime patch identified only
the expected certificate lifetime change.

## Credential findings

The pinned Talos versions default to 365 days for Kubernetes admin
certificates. Talos requires `os:admin` for both fetching a kubeconfig and
issuing a new Talos client online. The latter accepts a requested lifetime.
Kubeconfig retrieval uses the cluster setting for every request. Skip
renewal when a full hour would exceed the session deadline, even if this
ends access early. Local logout cannot revoke a copied certificate or
guarantee that an established connection closes.

## Proposed behavior

- Run `make -C clusters/<cluster> admin-session` from the workstation.
  Support Bash and Zsh. Show the active cluster and remaining time. Leave
  the parent shell alone.
- Require fresh authorization after one hour without operator activity
  or eight hours from the initial touch, whichever comes first. Background
  renewal and long-running watches must not reset the idle clock.
- Target one-hour Kubernetes credentials. Renew on demand during an active
  session and cap renewed lifetimes at the remaining session budget.
- End local access on shell exit. Never retain the Talos CA private key,
  wrapped identity plaintext or YubiKey responses for renewal. Keep session
  credentials in protected memory. Leave no persistent agent behind.
- Preserve single-command access outside a session. Reject expired sessions
  and cluster mismatches explicitly. Keep OpenTofu state key authorization
  and other secret recovery separate.

## Plan

- [x] Trace existing Talos and Kubernetes issuance, expiration and cleanup.
      Check whether both clusters can issue bounded credentials. Identify
      the minimum authority needed for renewal and what remains usable after
      logout, including copied credentials and established connections.
- [x] Set the one-hour Kubernetes admin certificate lifetime in both
      rendered bundles and add read-only smoke checks for newly issued clients.
- [x] Share full-config preview, no-reboot apply and drift checks across
      Trust and Backup. Verify the generated configurations offline.
- [x] Preview Trust, review the changes, apply and verify with smoke tests.
- [x] Preview Backup, review the changes, apply and verify with smoke tests.
- [ ] Review the security design with the operator. Define activity, suspend
      behavior, timeouts, reauthorization and handling of child processes.
      Document any gap between local cutoff and server-side expiry.
- [ ] Build a shared session launcher and lifecycle management with explicit
      cluster selection, protected memory, status and cleanup on exit or failure.
- [ ] Integrate pinned kubectl and talosctl with the selected session.
      Verify that other shells and clusters keep their existing behavior.
- [ ] Add bounded automatic renewal and test idle and absolute expiry with
      a controllable clock, including renewal failure and overlapping commands.
- [ ] Evaluate optional OpenTofu reuse of the Kubernetes client. Verify
      that state encryption keys still require independent authorization.
- [ ] Cover isolation, cleanup, secret-free diagnostics and non-session
      regressions in local tests. Run local CI and check hosted CI.
- [ ] Verify Bash and Zsh on Trust and Backup using read-only commands, repeated use,
      renewal, expiry, logout and a fresh YubiKey authorization.
- [ ] Update operator instructions and security policy, record the results
      and remaining limitations, close this worklog and resume Garage.
