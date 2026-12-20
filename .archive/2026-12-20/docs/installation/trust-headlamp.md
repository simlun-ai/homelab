# Trust Metrics Server and Headlamp rollout

Archived on 2026-12-20 from the [runbook at `f79956c`](https://github.com/simlun-ai/homelab/blob/f79956ca9219249750bc6aea29d2876f0c8d4757/docs/installation/trust-headlamp.md).
These excerpts describe the incremental rollout.

## CPU and memory metrics

Trust's Metrics Server serves the in-cluster `metrics.k8s.io` API. Review the
Trust infrastructure plan (`make -C clusters/trust tofu-plan`) for one new
Helm release, `helm_release.metrics_server`, then apply it with
`make -C clusters/trust tofu-apply`. After verification, check the plan again
and [publish the encrypted infrastructure state](../../../../runbooks/trust-opentofu-bootstrap.md#3-validate-plan-and-install). Metrics Server connects to the kubelet over HTTPS with
certificate verification disabled on that connection. The Kubernetes API
server verifies Metrics Server using cert-manager's CA bundle.

```sh
make -C clusters/trust kubectl KUBECTL_ARGS='top nodes'
```

Expect CPU and memory usage for `trust-cp1`, then refresh Headlamp's Nodes page.
If metrics are missing, check the `v1beta1.metrics.k8s.io` APIService and the
Metrics Server Deployment in `kube-system`.

## Deployment verification

On 2026-11-28, the operator verified LAN DNS and HTTPS at
`headlamp-trust.k8s-aux.simlun.se`, signed in with the viewer token, and
confirmed workload visibility and node CPU and memory in Headlamp. Metrics
Server also returned data for `trust-cp1` through `kubectl top nodes`.
Both Trust OpenTofu plans reported no changes. The encrypted [infrastructure
state](https://github.com/simlun-ai/homelab-opentofu-state/commit/fa36c8e) was
published at serial 9 and the encrypted [workload
state](https://github.com/simlun-ai/homelab-opentofu-state/commit/f81100a) at
serial 16.
