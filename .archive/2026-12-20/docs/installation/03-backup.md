# Backup infrastructure rollout results

Archived on 2026-12-20 from the [Backup runbook at `311a661`](https://github.com/simlun-ai/homelab/blob/311a66116831f51bb91c32c7d47af394969624af/docs/installation/03-backup.md).
These excerpts record the incremental installation. Smoke counts and state
serials reflect the installed components at each step.

## ZFS LocalPV

The operator validated the root, enrolled the key, and verified independent
YubiKey recovery. Private commit `0b93c74` added the wrapped infrastructure record.

During the original installation, OpenTofu created the three planned
resources, and all nine Backup smoke checks passed. The driver is ready on
`backup-cp1`, and `backup-zfs-retain` targets the encrypted `backup-data` pool.
The operator verified the encrypted infrastructure state envelope and
published the state to the private repository.

On 2026-12-18, explicitly setting `allow_volume_expansion = true` produced
an empty plan. The [pinned Kubernetes provider](https://github.com/hashicorp/terraform-provider-kubernetes/blob/v3.5.0/kubernetes/resource_kubernetes_storage_class_v1.go#L67-L72)
already defaults to `true`. All 18 Backup smoke checks passed, confirming
the live StorageClass allows expansion. A live PVC resize remains untested.

## MetalLB

During installation the webhook refused connections while Helm was
creating the pool and advertisement. Helm rolled back
`backup-metallb-config`. The operator verified the encrypted state and
ran `make -C clusters/backup tofu-plan` again. The retry created only the
configuration release. All 10 smoke checks passed. The operator verified
the encrypted state envelope and published serial 5 to the private state repository.

## Traefik

OpenTofu created the namespace and installed Traefik chart 43.2.0. All
11 smoke checks passed, including the IngressClass and Service checks.
The operator workstation connected to `10.10.0.210` on TCP port 443.
The operator verified the encrypted state envelope and published serial 7
to the private state repository.

## External Secrets Operator

The operator installed ESO 2.11.0 and all 12 Backup smoke checks passed.
The shared publisher verified the encrypted envelope and pushed infrastructure
state serial 9 to the private state repository at `2d830fa`.

## cert-manager

At `ae8ec0e`, both infrastructure roots validated after the chart pins
moved. The Trust plan was empty. Backup added only the `cert-manager`
namespace and release. All 31 smoke checks passed, including readiness of
the controller, webhook, CA injector and four `cert-manager.io` CRDs.
Backup had no ACME Issuer or ClusterIssuer. The repeat plan was empty.
The operator published encrypted `backup-infrastructure.tfstate`
[serial 11 at `d500f6c`](https://github.com/simlun-ai/homelab-opentofu-state/commit/d500f6ce71be6fd6671a08d96a7a859f509773b1)
on `main`.

## Metrics Server

On 2026-12-20 at `0f4a9b0`, OpenTofu added only `helm_release.metrics_server`
in `kube-system`. The local Issuer and Certificate reached Ready. The
`v1beta1.metrics.k8s.io` APIService became available with an injected CA
bundle and TLS verification enabled.

All 34 Backup smoke checks passed, including the node metrics request as
the Headlamp viewer. At verification time, `kubectl top nodes` reported
564m CPU (14%) and 2854 MiB memory (39%) for `backup-cp1`. The operator
also confirmed CPU and memory usage on Headlamp's Nodes page.
The repeat infrastructure plan was empty. The operator published encrypted
`backup-infrastructure.tfstate` [serial 12 at `1c6b448`](https://github.com/simlun-ai/homelab-opentofu-state/commit/1c6b4481b1321389b51d2e354298f8ea25c02d5d)
on `main`.
