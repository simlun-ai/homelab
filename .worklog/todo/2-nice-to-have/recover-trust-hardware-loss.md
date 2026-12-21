# Recover Trust after complete hardware loss

The [production restore](../../../runbooks/trust-openbao-restore.md) reuses the
original board and data mirror. Rehearse losing the board and all four SSDs
while the independent coordinator and recovery material survive.

## Next step

Use the [independent recovery environment](../1-planned/prepare-independent-recovery.md)
to inventory everything needed before power-on. Include the Talos identity,
encrypted OpenTofu states and keys, an R2 snapshot covering all required
Transit versions, and the inputs to rebuild the KMS adapter image.

## Expected follow-ups

- [ ] Adapt the [Trust registration procedure](../../../runbooks/trust-recovery.md#trust-pi-rebuild-checklist)
      to the replacement UUID and a new node KMS key. Preserve the old
      registration and key for any surviving disks.
- [ ] Rebuild on isolated replacement hardware with blank OS and data
      mirrors. Reconcile recovered state without registering nonexistent
      volumes. Restore OpenBao from R2 using the original unseal material.
- [ ] Repopulate [Zot](../../../runbooks/trust-zot.md#publish-the-first-image)
      from independent inputs. Verify the adapter image digest, pull,
      Transit decryption and dependent node unlock.
- [ ] Run the smoke suites and repeat plans. Document the tested recovery
      order, elapsed time and any remaining dependencies in the runbooks
      and emergency guide.
