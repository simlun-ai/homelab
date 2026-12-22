# Upgrade Garage on Backup and enable its built-in web UI

Give authorized operators HTTPS access to the [built-in administration UI](https://github.com/deuxfleurs-org/garage/blob/main-v2/doc/book/quick-start/_index.md#accessing-the-garage-web-administration-gui).
Keep `s3.k8s-aux.simlun.se` dedicated to S3.

## Next step

On the operator workstation, [repeat the Backup workload plan](../../docs/installation/03-backup.md#publish-backup-workload-state).
Require zero changes before publishing the encrypted state. Continue the
browser access review on [PR #100](https://github.com/simlun-ai/homelab/pull/100).

## Plan

- [x] Check the current deployment configuration. The [StatefulSet](../../clusters/backup/helm/charts/garage/templates/statefulset.yaml)
      uses a digest-pinned image and two [retained volumes](../../docs/garage-storage.md).
      The admin API is [bound to pod loopback](../../clusters/backup/helm/charts/garage/templates/config.yaml).
- [x] Select the release and image digest. Review compatibility with the
      existing metadata, single-node layout and configuration. Document
      [health checks, recovery prerequisites and rollback limits](#upgrade-safeguards).
- [x] Update the [failure procedure](../../runbooks/backup.md#troubleshoot-workload-delivery)
      and prevent automatic Helm rollback for the Garage upgrade.
- [x] Pin v2.6.0 in [chart 0.5.0](../../clusters/backup/helm/charts/garage/Chart.yaml).
      Update version references, run the [chart tests](../../tests/test_garage_chart.py)
      and check the live pod image against the chart in the smoke suite.
- [x] Confirm the node ID, layout and original claims. Review the live
      Backup workload plan and apply the approved upgrade.
- [x] After the approved rollout, verify [node identity, layout and volume bindings](../../runbooks/backup.md#verify-the-garage-server).
      Run Backup smoke tests and [signed S3 transfers](../../runbooks/backup.md#verify-garage-https)
      for both single-part and multipart objects before changing browser access.
- [x] Add an opt-in [Garage system test](../../runbooks/backup.md#verify-garage-https) with scoped credentials,
      checksum checks, cleanup, offline tests and runbook instructions.
- [ ] Agree on who needs access and how to handle the admin token. The UI
      shares port `3903` with the admin API. Restrict access to both.
- [ ] Configure local DNS, TLS and restricted routing for the proposed
      `https://garage.k8s-aux.simlun.se` endpoint. Update the operational
      guides and add read-only [Backup smoke checks](../../clusters/backup/smoke-tests/).
- [ ] Verify HTTPS, sign-in, sign-out and denied access from outside the
      approved scope. Repeat the smoke tests and signed S3 transfers using
      `make -C clusters/backup system-test-garage`.
- [ ] Update the [user guide](../../docs/user-guide.md#garage) and verify
      the service link, required privileges and sign-in instructions.
- [ ] Confirm [repeat plans show zero changes](../../runbooks/opentofu.md#review-and-publish-changes)
      before publishing each affected state. Record results and follow-ups
      for handoff.

## Live upgrade on 2026-12-22

The operator's plan and apply changed only `helm_release.garage` in place.
The upgrade took nine seconds. v2.6.0 reported one healthy node, layout
version 1, 5.0 TiB usable and an empty resync queue. The original node ID
and both PV bindings matched. All 34 Backup smoke checks passed.

The operator ran a one-off boto3 check over HTTPS. Both signed transfers
matched the original byte count and SHA-256. A single GET of the fresh
multipart object passed checksum validation. Cleanup succeeded.

## Release review

Selected [Garage v2.6.0](https://git.deuxfleurs.fr/Deuxfleurs/garage/releases/tag/v2.6.0).
Docker Hub returned the multi-platform image
`docker.io/dxflrs/garage:v2.6.0@sha256:4b5a318fc9fe2fbec5d3af590eeafe05d83492e6411266fa0b9e215c20264013`.
The `linux/amd64` binary reported both `lmdb` and `webadmin`.

[v2.5.0](https://git.deuxfleurs.fr/Deuxfleurs/garage/releases/tag/v2.5.0)
prohibits downgrade and requires bucket owner permission for lifecycle
configuration. Check affected clients before rollout. The existing S3
configuration worked in rehearsal. Consider setting the optional
[`public_endpoint`](https://github.com/deuxfleurs-org/garage/blame/v2.6.0/doc/book/reference-manual/configuration.md#L835-L860)
to `https://s3.k8s-aux.simlun.se` when adding the UI so it advertises the
correct S3 address.

## Upgrade safeguards

- The operator confirmed Garage holds no real data. Skip recovery copies
  for this rollout. Preserve both claims and the [original bindings](../../runbooks/backup-recovery.md#original-garage-bindings).
- The [Garage release](../../clusters/backup/tofu-workload/garage.tf) sets
  `atomic = false` and `wait = true` to prevent [automatic downgrade on failure](https://github.com/helm/helm/blob/v3.20.2/pkg/action/upgrade.go#L504-L539)
  while waiting for readiness.
- If startup fails, preserve both volumes and troubleshoot on v2.6.0.
  Never start v2.4.1 on upgraded data.

## Local checks

- The [system test](../../scripts/backup_garage_system_test.py) passed through
  Traefik v3.8.1 over HTTPS with disposable Garage v2.6.0 storage in BuildKit.
  The rehearsal called Garage locally in place of Kubernetes exec. No test
  buckets or keys remained after success or an injected verification failure.
  All [seven offline tests](../../tests/test_backup_garage_system_test.py) passed.
  The live operator run above used the original one-off script.
- `CI_MOCK_SWAP=1 make ci` passed, including the chart and smoke tests in
  the filtered build context. The upgrade commands passed `zsh -n`.
- Helm lint and 49 focused tests passed. Comparing the eight resources
  rendered from the previous and current charts showed only the pod image
  changed. The new smoke assertion rejects a stale tag or incorrect digest.
- OpenTofu formatting passed. The workstation validation target stopped
  because this host could not verify swap protection. A separate offline
  validation of the staged public root with the backend disabled passed.
  A mock plan confirmed Garage waits with rollback disabled and Headlamp
  retains automatic rollback. No live state or cluster was accessed.

## Isolated rehearsal

With external networking disabled, BuildKit ran the two pinned amd64
binaries as UID 1000 against disposable tmpfs volumes using the chart's
Garage configuration. The direct upgrade preserved node identity, layout
version 1 and both objects. Health passed and the UI served HTML on loopback.
Separately, v2.4.1 recovered the same identity and objects from a cold copy
made before the upgrade.

Signed boto3 1.45.5 transfers passed on both versions over loopback HTTP.
Byte counts and SHA-256 matched for 1 MiB and 17 MiB objects with an 8 MiB
multipart threshold and part size. A separate single GET of a fresh
multipart upload reproduced `FlexibleChecksumError` on v2.4.1 and passed
on v2.6.0. This rehearsal did not exercise live ZFS recovery or browser login.
