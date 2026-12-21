# Verify Headlamp on Trust

The [Trust workload root](trust-openbao.md#plan-and-apply) deploys
[Headlamp](https://headlamp-trust.k8s-aux.simlun.se/) at `10.10.0.203`.
Allow TCP 443 from the operator network. Headlamp terminates TLS with
a certificate from the production DNS-01 issuer.

## Deploy and verify

In a [Trust admin shell](02-trust.md#open-an-admin-shell), check the
certificate, rollout and `headlamp-https` address.

```zsh
kubectl -n headlamp wait --for=condition=Ready certificate/headlamp --timeout=5m &&
  kubectl -n headlamp rollout status deployment/headlamp --timeout=5m &&
  kubectl -n headlamp get service/headlamp-https
```

Open the [Nodes view](https://headlamp-trust.k8s-aux.simlun.se/c/trust/nodes).
Issue a one-hour viewer token and paste it into the sign-in form.

```zsh
make -s --no-print-directory -C clusters/trust headlamp-login-token | pbcopy
```

The [login helper](../../../../scripts/headlamp.py) reuses the Trust session or
prompts for a YubiKey touch outside a session. Keep the token out of logs.
Check that [`headlamp-viewer`](../../../../clusters/common/helm/values/headlamp-viewer.yaml)
can list nodes and workloads, see metrics, and cannot read Secrets or
change workloads. The pod uses a separate account.

## Certificate renewal

Headlamp v0.45.0 loads its TLS key pair at startup. After cert-manager renews
the Secret, restart `deployment/headlamp` in the `headlamp` namespace and
verify that the LAN endpoint serves the renewed certificate. Record the first
renewal check after deployment.

## CPU and memory metrics

The [Trust infrastructure root](../../runbooks/trust-opentofu-bootstrap.md#3-validate-plan-and-install)
installs Metrics Server. If the Nodes page lacks CPU or memory data,
check `kubectl top nodes` in a [Trust admin shell](02-trust.md#open-an-admin-shell).
Expect usage for `trust-cp1`. If missing, inspect the Metrics Server
Deployment in `kube-system` and `v1beta1.metrics.k8s.io` APIService.
The API server verifies Metrics Server using cert-manager's CA bundle.
Only the connection to the kubelet skips certificate verification.

## Deployment verification

On 2026-12-19, after sharing the chart pin, viewer permissions and login
helper with Backup, the Trust workload plan showed no changes. The
operator signed in with a fresh viewer token and confirmed node,
workload and metrics visibility.
