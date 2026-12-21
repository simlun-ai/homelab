# Future improvements

The [recovery worklog](../.worklog/todo/1-planned/prepare-independent-recovery.md) tracks both ideas for review after the homelab is fully running.

- Protect each YubiKey's HMAC slot against accidental or unauthorized reprogramming with a separate random six-byte programming access code per token, stored as a wrapped record in the repository.
- Enforce malicious-rollback protection for wrapped records using independently trusted expected revisions or digests, with a tested recovery mechanism.
