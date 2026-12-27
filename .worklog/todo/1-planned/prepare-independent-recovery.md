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
  authorize the existing Trust node key. Confirm the recovery copies and
  locations, UUID handling and LUKS header requirements. Unseal an existing
  disposable payload without the original coordinator, OpenBao, unlocked
  Trust storage or plaintext secrets on workstation disk. Carry forward verified OpenBao
  restore steps and record the coverage that still needs a drill.
  Identify the inputs needed for the separate
  [Trust hardware loss drill](../2-nice-to-have/recover-trust-hardware-loss.md).
- Rehearse a [Backup OS reinstall with retained Garage data](../../../runbooks/backup-recovery.md).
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
- Rehearse [workload credential rotation](../../../runbooks/workload-secrets.md#rotate-workload-credentials).
  Rotate Zot's publisher password and verifier together. Rotate Garage's RPC
  secret and admin token, verify ESO delivery and restart Garage. Test new
  access, rejection of old credentials and recovery after a partial rollout.
- Restore a snapshot containing multiple [Transit key versions](../../../runbooks/talos-kms-adapter.md#preserve-transit-recovery-checks).
  Verify each required version against its independent test ciphertext and
  confirm disks using older versions can still unlock.

## Sources

- [Required recovery scenarios](../../../docs/security/recovery-procedures.md#required-scenarios)
- [Independent coordinator-loss gate](../../../docs/security/trust-bootstrap-kms.md#independent-coordinator-loss-recovery-gate)
- [OpenBao recovery administration](../../../docs/security/openbao-unseal.md#recovery-administration)
- [Emergency guide completion criteria](../../../docs/emergency-recovery-guide.md#complete-before-relying-on-this-guide)
- [Rotation and rollback](../../../docs/security/rotation-and-rollback.md)
- [Deferred hardening ideas](../../../docs/future.md)
