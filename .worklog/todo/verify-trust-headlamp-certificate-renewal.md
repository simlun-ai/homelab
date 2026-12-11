# Verify Trust Headlamp certificate renewal

## Next step

Check whether cert-manager has renewed the Trust Headlamp certificate.
When it has, follow the runbook to restart Headlamp and verify that the
LAN endpoint serves the renewed certificate. The recorded deployment
check covers initial HTTPS access.

## Expected follow-ups

- Record the first renewal result in the Headlamp runbook. Carry that
  behavior into the Headlamp rollouts for the other clusters when they
  come online.

## Source

- [Headlamp certificate renewal](../../docs/installation/trust-headlamp.md#certificate-renewal)
