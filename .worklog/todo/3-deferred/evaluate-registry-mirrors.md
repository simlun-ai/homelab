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

- [Talos RegistryMirrorConfig](https://docs.siderolabs.com/talos/v1.14/configure-your-talos-cluster/images-container-runtime/pull-through-cache)
- [Trust Zot deployment](../../../runbooks/trust-zot.md)
