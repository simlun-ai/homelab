# Finish Trust coordinator authorization

## Next step

Review the deployed `ups-aux` workflow against the remaining workstation
authorization requirements. TLS, live node authorization, explicit lock,
same-boot recovery and one-hour window expiry have passed.

## Expected follow-ups

- Verify startup without Trust or OpenBao, SSH disconnect and restart
  during an active window. Check independent DNS and time readiness and
  settle any remaining admission restrictions on the shared VLAN.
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
