# Complete the hardware inventory

## Next step

Match the two current [Trust OS SSDs](../../../docs/inventory.md#mirror-assignments)
to their Ugreen adapter serials in UEFI. Keep the former rollback pair
distinct. Record the EEPROM version, boot order and observed USB boot
behavior at the next maintenance window. Compare the Trust hardware UUID
before and after firmware changes or reinstall when those occur.

## Expected follow-ups

- [ ] Identify the remaining Trust USB bridge details and record coordinator
      microSD models and capacities as hardware becomes available.
- [ ] Coordinate with [Pi](../1-planned/prepare-pi-bootstrap.md) and [Metal](../3-deferred/prepare-metal-bootstrap.md)
      enrollment to fill missing NIC addresses, switch models and disk
      assignments. Leave unobserved values marked TBD.
- [ ] Cross-check stable identifiers against cluster configuration and
      verify [inventory totals](../../../docs/inventory.md#summary), preserving
      the documented exclusions for boot media and spares.
