# Evaluate Talos registry mirroring

## Next step

Evaluate Talos registry mirroring and decide whether the other clusters
should share Trust's Zot or run local instances. Compare upstream selection,
pre-seeding, fallback, storage, and outage behavior. Preserve Trust's
ability to bootstrap and recover when Zot is unavailable.

## Expected follow-ups

- If a mirror design is selected, pin and deploy it in the affected clusters.
  Verify pulls, fallback, and Trust bootstrap recovery before relying on it.

## Sources

- [Trust follow-up work](../../docs/installation/02-trust.md#follow-up-work)
- [Trust Zot deployment](../../docs/installation/trust-zot.md)
