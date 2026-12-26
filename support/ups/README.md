# UPS coordinator management

Use the [base runbook](../../runbooks/ups-coordinator-base-setup.md)
for workstation setup, imaging, host verification and recovery.
`ups-aux` is verified. [`ups-pi`](../../.worklog/todo/1-planned/prepare-pi-bootstrap.md) and [`ups-metal`](../../.worklog/todo/3-deferred/prepare-metal-bootstrap.md) remain planned.
[NUT and exporters](../../.worklog/todo/1-planned/design-ups-shutdown.md) are pending.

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
- [Manage Certbot state](../../runbooks/trust-kms-cloudflare.md).
  The updated helpers store the public production chain separately from
  the wrapped identity on the coordinator. Compare `kms-acme-status`
  (saved) with `kms-tls-status` (active). The workstation supplies the
  Cloudflare token and Trust key in separate operations.
- [Rehearse and authorize automatic renewal](../../runbooks/trust-kms-cloudflare.md#automatic-renewal-on-ups-aux)
  on `ups-aux`. Each `kms-tls-authorize` starts the timer. Use
  `kms-renewal-status` to confirm `production_renewal_paused` is false
  and see the next run. Run `kms-renewal-smoke` after a successful
  `certbot` check.
