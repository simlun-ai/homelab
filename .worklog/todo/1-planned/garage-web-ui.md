# Upgrade Garage on Backup and enable its built-in web UI

## Next step

Backup [pins Garage v2.4.1](../../../clusters/backup/helm/charts/garage/Chart.yaml).
Review the upgrade path to v2.6.0 or a later compatible release. Garage
introduced its [built-in administration UI](https://github.com/deuxfleurs-org/garage/blob/main-v2/doc/book/quick-start/_index.md#accessing-the-garage-web-administration-gui)
in v2.6.0.

## Expected follow-ups

- [ ] Upgrade Garage first. Preserve the [existing volumes](../../../docs/garage-storage.md)
      and verify [signed S3 transfers](../../../runbooks/backup.md#verify-garage-https)
      before changing browser access.
- [ ] Review who needs administrative access and how to handle the admin
      token. The UI shares port `3903` with the admin API, currently
      [bound to loopback](../../../clusters/backup/helm/charts/garage/templates/config.yaml).
- [ ] Serve the built-in UI over HTTPS at the proposed address
      `https://garage.k8s-aux.simlun.se`. Configure local DNS, TLS and
      restricted access. Keep `s3.k8s-aux.simlun.se` dedicated to S3.
- [ ] Verify sign-in, sign-out and access limits. Add Backup smoke checks
      and repeat the signed S3 checks.
- [ ] Update the [user guide](../../../docs/user-guide.md#garage) with the
      UI link, required privileges and verified sign-in instructions.
