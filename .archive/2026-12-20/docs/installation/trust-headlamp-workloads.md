# Trust Headlamp workload rollout

Archived on 2026-12-20 from the [runbook at `d8777a3`](https://github.com/simlun-ai/homelab/blob/d8777a396c269e03f9ca81a46a4c22c872048760/docs/installation/trust-headlamp.md).
These excerpts describe the incremental rollout.

## First deployment

Run `make -C clusters/trust tofu-workload-plan`. Expect two additions for the
namespace and Helm release. Review the plan and run
`make -C clusters/trust tofu-workload-apply`.

## Hostname migration

Add the new UniFi A record before applying. On an existing installation the
workload plan should update only `helm_release.headlamp` in place. After
applying, wait for cert-manager to issue a certificate for the new name.
Confirm the certificate in `headlamp-tls` includes
`headlamp-trust.k8s-aux.simlun.se` before restarting Headlamp. The running
process uses the certificate it loaded at startup.

Verify HTTPS at the new hostname after the rollout and open the
[Trust Nodes view](https://headlamp-trust.k8s-aux.simlun.se/c/trust/nodes).
Remove the old UniFi record after verifying the new URL.
