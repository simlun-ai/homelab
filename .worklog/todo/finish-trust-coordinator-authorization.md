# Finish Trust coordinator authorization

## Next step

Review the deployed `ups-aux` workflow against the remaining workstation
authorization requirements. Start from the verified TLS listener and Trust
node authorization. Identify what the current helpers already cover and what
still needs work to deliver the one-hour KMS window over verified SSH.

## Expected follow-ups

- Verify authorized startup without Trust or OpenBao, along with
  disconnect, expiry, lock, and restart behavior. Reconcile stale UUID and
  pre-boot DNS/NTP notes with the live boot evidence, and settle any remaining
  admission restrictions on the shared VLAN.
- Integrate process-lifetime DNS/ACME authorization with scheduled
  certificate renewal and listener reload. Verify a due production renewal.
- Once the services are in place, review memory use and soak-test
  authorization, worker teardown, renewal, and retry paths. Use the resulting
  procedure in the [independent recovery drills](prepare-independent-recovery.md).

## Sources

- [Main coordinator checklist](../../docs/installation/01-main-coordinator.md#additional-kms-setup--todo)
- [Coordinator sessions](../../docs/security/coordinator-sessions.md#remaining-implementation-work)
- [Production Certbot lifecycle](../../docs/installation/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery)
- [Coordinator memory review](../../docs/installation/01-main-coordinator.md#final-follow-up-coordinator-memory-review)
