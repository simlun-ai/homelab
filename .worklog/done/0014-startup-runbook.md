# Start the installed homelab

Continue the [runbook cleanup](../done/0012-shared-runbooks.md) on
[PR #98](https://github.com/simlun-ai/homelab/pull/98). Document manual
startup with intact disks, identities and state.

- [x] Trace the coordinator, Trust and Backup boot dependencies and the
      separate TLS authorization, boot window and OpenBao unseal steps.
- [x] Write the startup checklist with bounded waits, failure guidance
      and links from the runbook index and emergency guide.
- [x] Check the commands offline, verify links, run local CI and stage
      for review. Keep the hardware drill in the existing UPS work queue.

The [startup runbook](../../runbooks/startup.md) covers the coordinator,
Trust and Backup in order. It closes the boot window as soon as the
Trust volumes unlock. It polls OpenBao status before unseal and waits
for pod readiness afterward.

Local fixtures exercised the Ansible and kubectl waits and the OpenBao
retry loop in Zsh and Bash. Shell syntax, Make targets, Markdown links
and `CI_MOCK_SWAP=1 make ci` passed (499 tests). No live hosts were
restarted. A full cold start and device power checks remain in the
[UPS work](../todo/design-ups-shutdown.md).
