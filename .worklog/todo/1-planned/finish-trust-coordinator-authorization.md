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
  certificate renewal and listener reload. Verify a due production
  renewal and recovery with an expired certificate.
- With swap disabled, check memory use at idle and under load. Soak-test
  authorization, worker teardown, renewal, reload and retry paths. Check
  for leaks and headroom for concurrent services. Use the resulting
  procedure in the [independent recovery drills](prepare-independent-recovery.md).

## Sources

- [Main coordinator operations](../../../runbooks/main-coordinator.md)
- [Coordinator sessions](../../../docs/security/coordinator-sessions.md#remaining-implementation-work)
- [Production Certbot lifecycle](../../../runbooks/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery)
