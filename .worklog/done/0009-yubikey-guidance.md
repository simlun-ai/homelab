# YubiKey guidance

Keep the public manifest and OpenBao declarations as the single inventory.
Follow up on the [secret inventory guide](0008-secret-inventory-guide.md)
on [PR #98](https://github.com/simlun-ai/homelab/pull/98).

- [x] Keep the security model, challenge format and maintenance rules in
  [YubiKey security](../../docs/security/yubikey.md).
- [x] Explain [use and recovery](../../secrets/yubikey.md) without copying
  the inventory. Confirm Trust and Backup both have separate infrastructure
  and workload state keys.
- [x] Update ownership and links, verify the public inventory and recovery
  references, run local CI and stage the documentation for review.

## Verification on 2026-12-21

Offline validation and both inventory views matched 22 wrapped records
and seven OpenBao declarations. Neither guide repeats their identifiers,
filenames or paths. The challenge and identifier templates and standalone
emergency instructions are unchanged.

Local `CI_MOCK_SWAP=1 make ci` passed all 497 tests. Active and archived
links passed. Two existing stale links in completed worklogs remain.
No live operations ran.
