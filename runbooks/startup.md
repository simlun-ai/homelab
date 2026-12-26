# Start the homelab

Use this after a complete shutdown with the original disks, keys and
cluster state intact. Power on one machine at a time. Leave installers
disconnected and keep the Trust Pi's UEFI card in place.

```text
Network, DNS and time
    |
    v
ups-aux      Authorize TLS, then open the Trust boot window
    |
    v
trust-cp1    Unlock STATE and EPHEMERAL, then close the window
    |        trust-data unlocks automatically
    |        Unseal OpenBao and check the Backup KMS adapter
    v
backup-cp1   Unlock through OpenBao Transit on Trust
             backup-data unlocks automatically
```

Run from the repository root on the [prepared workstation](../README.md#workstation-setup)
with the private records, local SSH agent and YubiKey. Start outside any
cluster admin shell. Follow the touch prompts. If a wait times out, check
the console and the linked runbook before continuing.

## 1. Start the network and coordinator

Restore the gateway, switches, DNS and Internet access for public NTP.
Power on **`ups-aux` (`10.10.0.5`)**. [Load the coordinator key](coordinator-ssh-key.md#load-before-management-operations)
if it is missing from your agent.

```zsh
make -C support/ups ssh-key-load
```

Wait up to three minutes for authenticated SSH, then check hardening and
the listener.

```zsh
(cd support/ups && .venv/bin/ansible ups-aux -i inventory.yaml -m ansible.builtin.wait_for_connection -a 'timeout=180 sleep=3') &&
  make -C support/ups -j1 verify-hardening kms-tls-status HOST=ups-aux
```

Expect zero changes, no failures and KMS locked. If KMS is active,
[resolve the existing window](main-coordinator.md#authorize-and-verify-the-locked-tls-listener) first.

If **TLS is already active**, run
`make -C support/ups -j1 kms-tls-check kms-renewal-status HOST=ups-aux`.
Expect an active timer and `production_renewal_paused` false. If needed,
[restore missing renewal](trust-kms-cloudflare.md#scheduling-and-recovery)
or [resume paused checks](trust-kms-cloudflare.md#resume-production-renewal).

If **TLS is disabled**, as expected after a restart, authorize and check it.

```zsh
make -C support/ups -j1 kms-tls-authorize kms-tls-status kms-tls-check HOST=ups-aux
```

Require trusted TLS and locked responses from both Seal and Unseal.

## 2. Unlock and start Trust

Open the one-hour boot window immediately before powering on Trust.

```zsh
make -C clusters/trust kms-window-open
```

Power on **`trust-cp1` (`10.10.0.10`)**. Watch the console. As soon as
`STATE` and `EPHEMERAL` unlock, close the window. Do this even if
Kubernetes is still starting. [If boot stalls, check the window](trust.md#console-and-boot-verification).

```zsh
make -C clusters/trust -j1 kms-window-lock kms-window-status
```

Require zero time remaining and no authorized nodes. TLS stays active.
Wait for the Kubernetes port, then open the Trust admin shell.

```zsh
support/ups/.venv/bin/ansible localhost -i localhost, -c local -m ansible.builtin.wait_for -a 'host=10.10.0.10 port=6443 timeout=300' &&
  make -C clusters/trust admin-session
```

At the `trust` prompt, wait for the node and check infrastructure.

```zsh
kubectl wait --for=condition=Ready node/trust-cp1 --timeout=5m &&
  make -C clusters/trust smoke-test-infrastructure
```

All Trust infrastructure checks must pass, including both encrypted volumes and the
[unlocked `trust-data` mirror](trust.md#verify-trust-data-storage-after-a-reboot).

## 3. Unseal OpenBao and check Backup KMS

Stay in the Trust shell. OpenBao can answer while sealed, before the pod
is Ready. Retry the read-only status check with five seconds between
attempts. The final attempt shows diagnostics if the wait fails.

```zsh
(for attempt in {1..30}; do make -s -C clusters/trust openbao-status 2>/dev/null && exit 0; sleep 5; done; make -C clusters/trust openbao-status)
```

Require `Initialized: True`. If it reports `False`, **stop and
[investigate recovery](trust-openbao-restore.md)**. Never initialize
OpenBao during startup.

If `Sealed: True`, [unseal with the original share](trust-openbao-initialize.md#unseal-and-verify).

```zsh
make -C clusters/trust openbao-unseal
```

Once unsealed, wait for OpenBao and the Backup KMS adapter.

```zsh
kubectl -n openbao wait --for=condition=Ready pod/openbao-0 --timeout=5m &&
  kubectl -n talos-kms rollout status deployment/talos-backup --timeout=5m &&
  make -C clusters/trust smoke-test-workload
```

All Trust workload checks must pass. After a long outage, [scheduled backup and restore checks](trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
can be stale until the next successful runs. Before starting Backup,
require a healthy OpenBao HTTPS endpoint and a reachable
[Backup KMS adapter](talos-kms-adapter.md#deploy-the-adapter).

Exit the Trust shell.

```zsh
exit
```

## 4. Start Backup

Power on **`backup-cp1` (`10.10.0.15`)**. Talos requests disk unlock from
the adapter on Trust. The YubiKey is needed for administration only.
Wait for the Kubernetes port, then open the Backup admin shell.

```zsh
support/ups/.venv/bin/ansible localhost -i localhost, -c local -m ansible.builtin.wait_for -a 'host=10.10.0.15 port=6443 timeout=300' &&
  make -C clusters/backup admin-session
```

If boot stalls, run `make -C clusters/backup install-status` and
[check Backup unlock](backup-recovery.md#verify-backup-kms-after-trust-recovery).

At the `backup` prompt, wait for the node, Garage and Headlamp.

```zsh
kubectl wait --for=condition=Ready node/backup-cp1 --timeout=5m &&
  kubectl -n garage rollout status statefulset/garage --timeout=5m &&
  kubectl -n headlamp rollout status deployment/headlamp --timeout=5m &&
  make -C clusters/backup smoke-test
```

All Backup checks must pass, including both encrypted volumes, the unlocked
`backup-data` mirror and [both applications](backup.md#verify-applications).
Exit the Backup shell.

```zsh
exit
```

## 5. Finish

If you loaded the coordinator SSH key for startup, remove it from the agent.

```zsh
make -C support/ups ssh-key-unload
```

Leave coordinator TLS active, the Trust boot window locked and OpenBao
unsealed. Both clusters should be running with their data mirrors unlocked.
