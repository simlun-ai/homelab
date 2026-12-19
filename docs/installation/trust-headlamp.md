# Deploy Headlamp on Trust

Headlamp serves the Trust cluster at `https://headlamp-trust.k8s-aux.simlun.se/`.
It terminates TLS using a certificate from Trust's production DNS-01 issuer.
The deployment uses the existing Trust MetalLB pool and requests
`10.10.0.203` on TCP 443. Add a local UniFi A record pointing to that address
and allow TCP 443 from the operator network.

## Deploy and verify

Run `make -C clusters/trust tofu-workload-plan`. Expect two additions for the
namespace and Helm release. Review the plan and run
`make -C clusters/trust tofu-workload-apply`.

Check that `certificate/headlamp` is Ready and `deployment/headlamp` is
available in the `headlamp` namespace. Verify that `service/headlamp-https`
has the planned IP and open the LAN URL.

From the operator workstation, issue a viewer token and paste it into the
Headlamp sign-in form.

```sh
make -s --no-print-directory -C clusters/trust headlamp-login-token | pbcopy
```

The [shared login helper](../../scripts/headlamp.py) reuses a Trust admin
session or prompts for a YubiKey touch outside a session. Exit any other
cluster's session first. Keep the token out of terminal output and logs.
The command requests a one-hour Kubernetes token for
[`headlamp-viewer`](../../clusters/common/helm/values/headlamp-viewer.yaml),
which uses the built-in `view` role and has
read-only access to node objects. Check that
the UI can list nodes and workloads and that the viewer cannot read Secrets
or change workloads. The Headlamp pod uses a separate service account.

Verify a clean workload plan and
[publish the encrypted workload state](trust-openbao.md#publish-encrypted-workload-state).

## Move an existing installation to the cluster-specific hostname

Add the new UniFi A record before applying. On an existing installation the
workload plan should update only `helm_release.headlamp` in place. After
applying, wait for cert-manager to issue a certificate for the new name.
Confirm the certificate in `headlamp-tls` includes
`headlamp-trust.k8s-aux.simlun.se` before restarting Headlamp. The running
process uses the certificate it loaded at startup.

Verify HTTPS at the new hostname after the rollout and open the
[Trust Nodes view](https://headlamp-trust.k8s-aux.simlun.se/c/trust/nodes).
Remove the old UniFi record after verifying the new URL.

## Certificate renewal

Headlamp v0.45.0 loads its TLS key pair at startup. After cert-manager renews
the Secret, restart `deployment/headlamp` in the `headlamp` namespace and
verify that the LAN endpoint serves the renewed certificate. Record the first
renewal check after deployment.

## CPU and memory metrics

Trust's Metrics Server serves the in-cluster `metrics.k8s.io` API. Review the
Trust infrastructure plan (`make -C clusters/trust tofu-plan`) for one new
Helm release, `helm_release.metrics_server`, then apply it with
`make -C clusters/trust tofu-apply`. After verification, check the plan again
and [publish the encrypted infrastructure state](../../runbooks/trust-opentofu-bootstrap.md#3-validate-plan-and-install). Metrics Server connects to the kubelet over HTTPS with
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

On 2026-12-19, after sharing the chart pin, viewer permissions and login
helper with Backup, the Trust workload plan showed no changes. The
operator signed in with a fresh viewer token and confirmed node,
workload and metrics visibility.
