# Upgrade Garage on Backup and enable its built-in web UI

Give authorized operators HTTPS access to the [built-in administration UI](https://github.com/deuxfleurs-org/garage/blob/main-v2/doc/book/quick-start/_index.md#accessing-the-garage-web-administration-gui).
Keep `s3.k8s-aux.simlun.se` dedicated to S3.

## Next step

Review the staged chart, certificate change and login helper for
[PR #100](https://github.com/simlun-ai/homelab/pull/100). After approval
and push, [check LAN isolation and DNS](../../runbooks/backup.md#check-the-garage-network-boundary),
then [update Trust before Backup](../../runbooks/backup.md#update-an-existing-garage-v260-deployment).
Backup still runs chart 0.5.0 with administration on pod loopback.

## Plan

- [x] Check the current deployment configuration. The [StatefulSet](../../clusters/backup/helm/charts/garage/templates/statefulset.yaml)
      uses a digest-pinned image and two [retained volumes](../../docs/garage-storage.md).
      The original deployment bound administration to pod loopback.
- [x] Select the release and image digest. Review compatibility with the
      existing metadata, single-node layout and configuration. Document
      [health checks, recovery prerequisites and rollback limits](#upgrade-safeguards).
- [x] Update the [failure procedure](../../runbooks/backup.md#troubleshoot-workload-delivery)
      and prevent automatic Helm rollback for the Garage upgrade.
- [x] Pin v2.6.0 in chart 0.5.0.
      Update version references, run the [chart tests](../../tests/test_garage_chart.py)
      and check the live pod image against the chart in the smoke suite.
- [x] Confirm the node ID, layout and original claims. Review the live
      Backup workload plan and apply the approved upgrade.
- [x] After the approved rollout, verify [node identity, layout and volume bindings](../../runbooks/backup.md#verify-the-garage-server).
      Run Backup smoke tests and [signed S3 transfers](../../runbooks/backup.md#verify-garage-https)
      for both single-part and multipart objects before changing browser access.
- [x] Add an opt-in [Garage system test](../../runbooks/backup.md#verify-garage-https) with scoped credentials,
      checksum checks, cleanup, offline tests and runbook instructions.
- [x] Confirm a zero-change Backup workload plan and publish the upgraded state.
- [x] Rehearse scoped login, browser sign-out and server-side revocation
      with disposable Garage v2.6.0 credentials.
- [x] Agree on the trusted LAN, shared Traefik and full Garage administration.
- [x] Configure the two-name certificate, separate HTTPS route, login helper,
      [smoke checks](../../clusters/backup/smoke-tests/) and operational guides.
- [ ] Verify the network boundary and local DNS. Apply the Trust workload
      change and confirm the new certificate reaches Backup before routing.
- [ ] Apply [chart 0.6.0](../../clusters/backup/helm/charts/garage/Chart.yaml) on Backup and verify the original node and claims.
- [ ] Verify HTTPS, sign-in, sign-out and denied access from outside the
      approved scope. Repeat the smoke tests and signed S3 transfers using
      `make -C clusters/backup system-test-garage`.
- [x] Update the [user guide](../../docs/user-guide.md#garage-administration) for full admin access.
- [ ] Verify the live service link, privileges and sign-in instructions.
- [ ] After each rollout, confirm [repeat plans show zero changes](../../runbooks/opentofu.md#review-and-publish-changes)
      before publishing each affected state. Record results and follow-ups for handoff.

## Live upgrade on 2026-12-22

The operator's plan and apply changed only `helm_release.garage` in place.
The upgrade took nine seconds. v2.6.0 reported one healthy node, layout
version 1, 5.0 TiB usable and an empty resync queue. The original node ID
and both PV bindings matched. All 34 Backup smoke checks passed.

The operator ran a one-off boto3 check over HTTPS. Both signed transfers
matched the original byte count and SHA-256. A single GET of the fresh
multipart object passed checksum validation. Cleanup succeeded.

The repeat Backup workload plan reported zero changes. The operator
published encrypted `backup-workload.tfstate` serial 8 to the private
state repository's `main` at `61c62bac3b9c79f489562b1ebf8dbf0b24a5a334`.

## Browser access review

Garage v2.6.0 [embeds webadmin v0.2.2](https://github.com/deuxfleurs-org/garage/blob/v2.6.0/nix/webadmin.nix).
In isolated Chromium with the chart configuration, `/` redirected to
`/ui/`. Anonymous requests to the UI, `/health` and `/metrics` returned
200. `/v2/GetClusterStatus` returned 403 without a token.

A one-hour [scoped admin token](https://github.com/deuxfleurs-org/garage/blob/v2.6.0/doc/book/reference-manual/admin-api.md#user-defined-api-tokens)
loaded the dashboard and the bucket and key lists. The UI saves the bearer
token in [local storage](https://git.deuxfleurs.fr/Deuxfleurs/garage-webadmin/src/tag/v0.2.2/src/store.ts).
Sign Out cleared the saved login, but the same token still returned 200
for cluster status. Deleting the token in Garage changed that to 403.
These checks used loopback in a disposable environment.

### Approved access model

- Use the existing Headlamp network boundary. Point the UniFi A record for
  `garage.k8s-aux.simlun.se` at shared Traefik on `10.10.0.210:443`.
  Verify the firewall blocks untrusted clients even with a forced address.
  No additional MetalLB address or per-host source filter is planned.
- Extend the [Garage certificate](../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
  through the existing Trust publisher and Backup reader. Check both names
  and compare the synced and served leaves. S3 retains its own host and Service.
- Allow the root redirect, UI assets and v2 admin API through Traefik.
  Exclude health, metrics and legacy routes. Keep RPC on loopback. Account
  for a single-pod restart and direct HTTP access to port 3903 from the
  cluster network. Require authentication for metrics and administration.
- Use the [login helper](../../scripts/login_token.py) to issue a fresh
  one-hour full admin token. Keep the [permanent server token](../../secrets/openbao/workload-kv/backup/garage/admin-token.yaml)
  out of the browser. Full administration can change layout, create more
  tokens and [reveal S3 secrets](https://github.com/deuxfleurs-org/garage/blob/v2.6.0/src/api/admin/key.rs#L97-L138).
  Verify private browsing, clipboard handling, sign-out, expiry and explicit
  revocation with the [operator instructions](../../docs/user-guide.md#garage-administration).

## Release review

Selected [Garage v2.6.0](https://git.deuxfleurs.fr/Deuxfleurs/garage/releases/tag/v2.6.0).
Docker Hub returned the multi-platform image
`docker.io/dxflrs/garage:v2.6.0@sha256:4b5a318fc9fe2fbec5d3af590eeafe05d83492e6411266fa0b9e215c20264013`.
The `linux/amd64` binary reported both `lmdb` and `webadmin`.

[v2.5.0](https://git.deuxfleurs.fr/Deuxfleurs/garage/releases/tag/v2.5.0)
prohibits downgrade and requires bucket owner permission for lifecycle
configuration. Check affected clients before rollout. The existing S3
configuration worked in rehearsal. Keep the S3 configuration unchanged.

## Upgrade safeguards

- The operator confirmed Garage holds no real data. Skip recovery copies
  for this rollout. Preserve both claims and the [original bindings](../../runbooks/backup-recovery.md#original-garage-bindings).
- The [Garage release](../../clusters/backup/tofu-workload/garage.tf) sets
  `atomic = false` and `wait = true` to prevent [automatic downgrade on failure](https://github.com/helm/helm/blob/v3.20.2/pkg/action/upgrade.go#L504-L539)
  while waiting for readiness.
- If startup fails, preserve both volumes and troubleshoot on v2.6.0.
  Never start v2.4.1 on upgraded data.

## Chart 0.6.0 local checks

- The [Trust publisher](../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
  now requests both names on one certificate. Public Trust and Backup
  workload roots validated with their backends disabled. The Backup mock
  plan kept Garage rollback disabled. Only the existing ConfigMap and
  StatefulSet changed in the rendered Garage manifests. The new resources
  are the administration Service and Ingress. No live UI plan or apply ran.
- In isolated BuildKit, Traefik v3.8.1 used equivalent file routes and
  disposable TLS with Garage v2.6.0. Chromium loaded the dashboard using
  a one-hour token with scope `*`. Sign Out cleared local storage. Server
  revocation and expiry of a separate three-second token each changed
  cluster status from 200 to 403. Anonymous status returned 403. Health,
  metrics and legacy routes returned 404. Direct metrics required a token.
- The [S3 system test](../../scripts/backup_garage_system_test.py) passed
  again with both routes, including cleanup after an injected failure.
  These rehearsals used local CLI calls in place of Kubernetes exec.
- Helm lint, secrets validation, 79 focused tests and `CI_MOCK_SWAP=1 make ci`
  passed. The Backup workload suite now has 19 checks, 36 with infrastructure.
  Local documentation links, zsh examples and simulated token deletion
  passed. The live UI, network boundary and repeatable S3 target remain
  unverified.

## Upgrade and system test checks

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
