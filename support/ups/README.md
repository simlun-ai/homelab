# UPS coordinator management

Use the [base runbook](../../runbooks/ups-coordinator-base-setup.md)
for workstation setup, imaging, host verification and recovery.

## Preview and apply configuration

Run Make from the homelab root with `-C support/ups` and one
[`HOST`](inventory.yaml). [Load the shared key](../../runbooks/coordinator-ssh-key.md#load-before-management-operations)
first. Follow the [update procedure](../../runbooks/ups-coordinator-base-setup.md#check-or-update-an-installed-coordinator)
to review changes before applying them.

| Target | Purpose |
| --- | --- |
| `verify-hardening` | Read-only access, security configuration and active memory checks. |
| `diff` | Preview both plays on a provisioned host with Ansible check mode and diffs. |
| `apply` | Bootstrap and harden in order. Each play reconnects and checks access. |
| `bootstrap` | Install Python prerequisites, configure passwordless sudo and replace authorized keys. Only this target accepts `ASK_BECOME_PASS=1`. |
| `verify` | Check base access alone. |
| `harden` | Apply the [shared policy](../../docs/security/coordinator-hardening.md) after separate bootstrap. |

[Migrate existing SSH access](../../runbooks/coordinator-ssh-key.md#authorize-on-the-pis)
before replacing keys. Ansible checks host keys strictly and keeps facts
in memory. [Reboot manually when required](../../runbooks/ups-coordinator-base-setup.md#reboot-and-verify).
[Console password delivery](../../runbooks/coordinator-passwords.md)
uses the shared workstation Python environment and runs outside Ansible.

## Local UPS monitoring

Use [the monitoring runbook](../../runbooks/ups-monitoring.md) for
`nut-install` and read-only `verify-nut`. Both require `HOST=ups-aux`.
Base `diff` and `apply` do not manage NUT.

## Static checks

The [pinned Ansible tools](requirements.txt) run from the scope's
`.venv` on [supported Python versions](https://docs.ansible.com/projects/ansible/latest/reference_appendices/release_and_maintenance.html).
[Workstation setup](../../README.md#workstation-setup) checks the inventory and
playbook syntax. To repeat those checks offline after edits, run

```zsh
make -C support/ups inventory syntax
```

[Local CI](../../ci/README.md) includes `make ansible-lint` with the
containerized safety profile. Neither check connects to a coordinator.

## Trust KMS on ups-aux

- [Check status and authorize TLS](../../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
  after a restart. Leave the node key locked until [Trust boots](../../runbooks/trust.md#console-and-boot-verification).
- [Install](../../docs/installation/01-main-coordinator.md#stage-the-locked-service) or
  [update the service](../../runbooks/main-coordinator.md#replace-a-card-or-update-the-service)
  separately from base configuration. Staging can restart the service.
- [Check certificate lifetimes and estimated renewal](../../runbooks/cert-ttl.md)
  with `make -C support/ups cert-ttl HOST=ups-aux`.
- [Manage Certbot state](../../runbooks/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery)
  and [compare the saved and served certificates](../../runbooks/trust-kms-cloudflare.md#compare-saved-and-served-certificates).
- [Check automatic renewal](../../runbooks/trust-kms-cloudflare.md#verify-a-timer-run)
  or [troubleshoot the timer](../../runbooks/trust-kms-cloudflare.md#scheduling-and-recovery).
