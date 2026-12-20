# Backup workload rollout results

Archived on 2026-12-20 from the [Backup runbook at `b1bda35`](https://github.com/simlun-ai/homelab/blob/b1bda355958d30f6bea766600c17847f3d501242/docs/installation/03-backup.md).
These excerpts record the incremental Garage and Headlamp rollout.
Check counts and state serials reflect each stage of the installation.

## Garage DNS and certificate delivery

Point the local UniFi A record for `s3.k8s-aux.simlun.se` at `10.10.0.210`.
The gateway resolver and workstation returned that address, and TCP 443
connected by hostname from the workstation.

Trust [published the production certificate](../../../../docs/installation/trust-cert-manager.md#first-production-publication)
to [`workload-kv/backup/garage/tls`](../../../../secrets/openbao/workload-kv/backup/garage/tls.yaml)
on 2026-12-13. Backup's Garage reader synced it into a local TLS Secret.
On 2026-12-16 the public leaf certificate fingerprints matched on Trust
and Backup. The [live HTTPS check](../../../../docs/installation/03-backup.md#garage-https-results) confirmed that
Traefik served the same certificate.

During the original TLS rollout, Trust applied all four operations and
verified the issuer, role and policy.
A repeat preview reported zero operations.
The subsequent [Garage TLS sync](../../../../docs/installation/03-backup.md#review-backup-reader-access)
verified delivery through this reader. The [server reader](../../../../docs/installation/03-backup.md#provision-garage-server-secrets)
now has separate grants for the RPC secret and administration token.

## Workload key enrollment

The operator validated the root on the workstation, enrolled the workload
key and verified independent YubiKey recovery. The wrapped record is
included in the private submodule pin at `27077dc`.

## Garage readers and server secrets

On 2026-12-18 the [first Garage seed](../../../../docs/installation/trust-workload-secrets.md#check-and-seed)
created both server entries. The check confirmed all six entries were
`PRESENT` and the repeat seed created nothing. Rotation is a separate operation.

The original TLS apply created the namespace and two Helm releases.
All 15 Backup smoke checks passed.

**Result (2026-12-18)** OpenTofu updated both Helm releases in place with
no additions or destroys. All 18 Backup smoke checks passed, including
reader token grants, both SecretStores and all three ExternalSecrets.
The operator published encrypted `backup-workload.tfstate` serial 2 at
`23746ba` on the state repository's `main` branch.

## Garage deployment and persistence

The operator applied the reviewed workload plan at `1fa3ddf`. OpenTofu
created both claims and upgraded the Garage chart from `0.2.0` to `0.3.0`
in place. It destroyed nothing. All 21 Backup smoke checks passed,
including the server rollout, bound storage and internal S3 Service.

On 2026-12-19, Garage v2.4.1 reported one healthy node on `backup-cp1`
with layout version 1, zone `dc1` and 5.0 TiB usable capacity. The node ID
was `f09fdf5041f6e580fb6a991afcbf305db9226ad2e089e4b0e3b5b05676246128`.
Use these bindings when checking recovery. Each PV name equals its
`zfs.csi.openebs.io` volume handle. Both PVs have reclaim policy `Retain`.

| Claim | PV name and CSI handle | Mounted ZFS dataset | Quota |
| --- | --- | --- | ---: |
| `garage-meta` | `pvc-64780596-17e5-4b32-bd0f-cd5e3525ed31` | `backup-data/pvc-64780596-17e5-4b32-bd0f-cd5e3525ed31` | 64 GiB |
| `garage-data` | `pvc-49221ec8-d481-4e1b-8408-ce4ac64c87e6` | `backup-data/pvc-49221ec8-d481-4e1b-8408-ce4ac64c87e6` | 5 TiB |

The mirror was online with no known data errors. Both datasets reported
`encryptionroot=backup-data`, `encryption=aes-256-gcm`, `keystatus=available`
and `compression=lz4`. Both had `reservation`, `refreservation` and
`refquota` set to `none`.

Through a loopback port-forward to the Garage Service, the operator
uploaded a random 1 MiB object and verified its SHA-256 before and after
replacing `garage-0`. The Garage node ID, PVC and PV UIDs and both CSI
handles stayed the same. Cleanup removed the object, scoped key
and bucket. The operator published encrypted `backup-workload.tfstate`
serial 4 to `homelab-opentofu-state` on `main` at `2da816b`.

## Garage HTTPS

On 2026-12-19 the operator applied the reviewed plan at `921cb1c`.
OpenTofu upgraded only `helm_release.garage` from chart `0.3.0` to
`0.4.0` in place. All 23 Backup smoke checks passed, including the
S3-only Ingress and the expected anonymous `AccessDenied` response.

The operator workstation verified the chain and hostname at
`https://s3.k8s-aux.simlun.se` via Traefik at `10.10.0.210:443`.
The served leaf's SHA-256 fingerprint matched `garage/garage-tls` and
the fingerprint recorded on Trust on 2026-12-16.

Signed uploads and downloads passed for a 1 MiB object and a 17 MiB
object in three parts. Both downloads matched the original byte count
and SHA-256. The multipart test used a ranged download. The
[single-GET checksum issue](../../../../docs/installation/03-backup.md#verify-garage-https) remains relevant when
testing each backup client's restore path. The operator removed both
objects, the scoped key and the bucket, then published encrypted
`backup-workload.tfstate` serial 5 to `homelab-opentofu-state` on
`main` at `e079ea2`.

## Headlamp DNS and reader setup

On 2026-12-19, the UniFi resolver and the operator workstation both
resolved `headlamp-backup.k8s-aux.simlun.se` to `10.10.0.210`. The
workstation reached Traefik on TCP 443. To repeat the connectivity check,
run from the workstation.

```zsh
dig +short @10.10.0.1 headlamp-backup.k8s-aux.simlun.se A &&
  getent ahostsv4 headlamp-backup.k8s-aux.simlun.se &&
  nc -vz -w 5 headlamp-backup.k8s-aux.simlun.se 443
```

On 2026-12-19, the inventory passed with 22 wrapped records and seven
OpenBao declarations. Trust reconciled the two planned Backup reader
operations. Readback matched the inventory and the repeat preview was
empty. OpenTofu added only the publisher namespace and release. All 25
Trust checks passed, including both certificate publishers. All seven
OpenBao entries were present and the follow-up plan was empty. The operator
published [Trust workload state serial 22](https://github.com/simlun-ai/homelab-opentofu-state/commit/998b050).

Backup then added only the namespace and `openbao-readers` release for
Headlamp. All 23 checks passed, including the reader's token grant,
the `headlamp-tls` SecretStore and Garage HTTPS. The repeat plan was empty.
The operator published [Backup workload state serial 6](https://github.com/simlun-ai/homelab-opentofu-state/commit/e332fe9).
That checkpoint preceded the application's ExternalSecret.

## Backup Headlamp

On 2026-12-19, OpenTofu added only `helm_release.headlamp` at `c6c68a1`.
The `headlamp-tls` ExternalSecret reached Ready and all 29 Backup smoke
checks passed. Traefik returned HTTP 200 for `headlamp-backup.k8s-aux.simlun.se`
at `10.10.0.210:443`. OpenSSL verified the chain and hostname. The served
leaf's SHA-256 fingerprint matched the certificate in `headlamp/headlamp-tls`.

The operator signed in with a one-hour viewer token and confirmed that the
`backup` context showed `backup-cp1` and the Garage and Headlamp workloads.
The repeat workload plan showed no changes. The operator published encrypted
`backup-workload.tfstate` [serial 7 at `25f06c4`](https://github.com/simlun-ai/homelab-opentofu-state/commit/25f06c42a4c4d40b147ffd78b3b0d44e6c112533)
on `main`.
