# Live system tests

## Routine smoke tests

Run these **read-only** checks from the repository root on the
[management workstation](../README.md#workstation-setup) on the target LAN.
Use separate admin shells for Trust and Backup or touch the YubiKey when
prompted. Every check should pass. For a cold start, follow the [startup order](startup.md).

| Command | Infrastructure | Workloads |
| --- | --- | --- |
| [`make -C clusters/trust smoke-test`](trust.md#smoke-test-the-running-installation) | Talos, Kubernetes, ZFS, networking, metrics, coordinator KMS TLS | OpenBao, [scheduled backup and restore](trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore), secrets, certificates, Zot, Headlamp, Backup KMS adapter |
| [`make -C clusters/backup smoke-test`](backup.md#smoke-test-the-running-installation) | Talos, Kubernetes, encrypted storage, networking, ingress, metrics | OpenBao access, secret sync, Garage routing and access restrictions, Headlamp and viewer permissions |

Each command runs both columns. During rollout, replace `smoke-test` with
`smoke-test-infrastructure` or `smoke-test-workload` to run just that column.

## After a change

| What changed | Additional test | What to verify |
| --- | --- | --- |
| UPS host | [`make -C support/ups verify-hardening HOST=ups-aux`](ups-coordinator-base-setup.md#check-or-update-an-installed-coordinator) | Load the SSH key. Check SSH, sudo, firewall, updates and memory protections. Use `verify` for base setup alone. |
| UPS monitoring | [`make -C support/ups verify-nut HOST=ups-aux`](ups-monitoring.md#verify-monitoring) | After NUT installation, updates, USB changes or reboot. Load the SSH key for passwordless sudo. Read-only checks cover shutdown safeguards, loopback access and live UPS status. No cleanup. |
| Coordinator KMS | [`make -C support/ups kms-tls-check HOST=ups-aux`](main-coordinator.md#authorize-and-verify-the-locked-tls-listener) | With KMS locked, TLS succeeds and Seal and Unseal are denied. |
| TLS | [`cert-ttl` per target](cert-ttl.md) · [Trust to Backup delivery](certificate-delivery.md) | Saved and served certificates match. Review expiry and renewal dates. |
| Secrets or grants | [`make -C secrets check`](workload-secrets.md#check-and-seed) | Touch the YubiKey to verify OpenBao metadata and Transit versions, then [check delivery](workload-secrets.md#verify-secret-delivery). |
| Backup access to Trust | [`make -C clusters/backup eso-preflight`](../docs/installation/03-backup.md#check-dns-and-openbao-from-backup) | Backup admin shell. A **temporary pod** checks DNS, HTTPS and unsealed OpenBao. |
| Trust cert-manager or DNS token | [`make -C clusters/trust integration-test-dns01`](trust-cert-manager.md#verify-staging-dns-01) | Trust admin shell. **Real DNS challenge** with staging issuance and namespace cleanup. |
| Garage or S3 routing | [`make -C clusters/backup system-test-garage`](backup.md#verify-garage-https) | **Writes data.** Signed single-part and multipart transfers, checksums and cleanup of objects, key and bucket. |
| User access | [Headlamp](headlamp.md) · [Garage](backup.md#verify-garage-administration) · [LAN boundary](backup.md#check-the-garage-network-boundary) · [Zot](trust-zot.md#enroll-the-publisher) | Verify sign-in, metrics, network restrictions and anonymous upload denial. |

## Coordinator renewal and recovery

- [Rehearse ACME on ups-aux](trust-kms-cloudflare.md#wrapped-staging-state-initialize-recover-and-recreate)
  with `kms-acme-state` in staging. This updates the wrapped staging record.
- After a successful production job, run
  `make -C support/ups kms-renewal-smoke HOST=ups-aux` to verify the timer,
  current authorization, check mode and served certificate. To
  [verify a timer run](trust-kms-cloudflare.md#verify-a-timer-run), compare
  status before and after the scheduled check without starting a job.
- After a helper update, [run the job manually](trust-kms-cloudflare.md#verify-the-production-check)
  with `kms-renewal-check`. This can **renew and reload** a due certificate.
  Expect `last_check_mode` to be `certbot` with renewal enabled.
- **Maintenance only** — [KMS key reuse with `kms-probe-seal` and `kms-probe-unseal`](main-coordinator.md#check-key-reuse-across-two-windows),
  [TLS restart](main-coordinator.md#restart-or-revoke-tls), [Trust boot](trust.md#console-and-boot-verification),
  [Backup unlock](backup-recovery.md#verify-backup-kms-after-trust-recovery)
  and [Garage persistence across pod replacement](backup.md#verify-the-garage-server).
- [Inspect an isolated OpenBao restore](trust-openbao-backup-operations.md#inspect-a-restored-instance-or-test-an-upgrade)
  and resume the schedule afterwards. Reserve [`openbao-restore-verify`](trust-openbao-restore.md#import-and-unseal)
  for **production recovery**.
