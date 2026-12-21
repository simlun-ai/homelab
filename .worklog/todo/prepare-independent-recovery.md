# Prepare the independent recovery environment

## Next step

Inventory the independently available recovery tools, verified images,
wrapped records, and key generations. Use the existing offline HSM bundle
and the verified Trust production restore as starting evidence. Verify
that a recovery workstation can acquire and use the necessary inputs
without a running Trust cluster.

## Expected follow-ups

- Drill token loss or failure with an alternate token and separately with
  the Level 1 software fallback. Reach and verify OpenBao recovery
  administration and representative reads in isolation. Settle the
  scoped administration credential and its lifecycle before revisiting
  the retained bootstrap root token.
- Rebuild a coordinator from independent inputs, verify SSH identity, and
  authorize the existing Trust node key. Carry forward verified OpenBao
  restore steps and record the coverage that still needs a drill.
- Rehearse a [Backup OS reinstall with retained Garage data](../../runbooks/backup-recovery.md).
  Verify automatic mirror unlock, both original bindings, the node ID and
  data after recovering Kubernetes state. Keep untouched recovery copies.
- Complete and distribute the standalone Emergency Recovery Guide with
  tested commands, acquisition references, integrity checks, and recovery
  evidence. Keep protected recovery material out of the guide.
- With recovery proved, write and rehearse token replacement, golden-key
  migration, credential rotation, node KMS/Transit key migration, and old
  generation retirement. Revisit programming access codes and stronger
  rollback enforcement after the homelab rollout, as documented in the future
  list.

## Sources

- [Required recovery scenarios](../../docs/security/recovery-procedures.md#required-scenarios)
- [Independent coordinator-loss gate](../../docs/security/trust-bootstrap-kms.md#independent-coordinator-loss-recovery-gate)
- [OpenBao recovery administration](../../docs/security/openbao-unseal.md#recovery-administration)
- [Emergency guide completion criteria](../../docs/emergency-recovery-guide.md#complete-before-relying-on-this-guide)
- [Rotation and rollback](../../docs/security/rotation-and-rollback.md)
- [Deferred hardening ideas](../../docs/future.md)
