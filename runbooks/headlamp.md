# Sign in to Headlamp

Use the admin shell for the cluster you want to view. Check its HTTPS
endpoint before signing in. The [login helper](../scripts/login_token.py)
reuses the matching session or prompts for a YubiKey touch outside a
session. Each command copies a one-hour viewer token directly to the
clipboard. Keep it out of terminal output and logs.

## Trust

The [Trust workload root](trust-workloads.md#plan-and-apply) exposes
`headlamp-https` at `10.10.0.203:443` on the operator network. Headlamp
terminates TLS with a certificate from the production DNS-01 issuer.

In a [Trust admin shell](trust.md#open-an-admin-shell), check the
certificate, rollout and `headlamp-https` address.

```zsh
kubectl -n headlamp wait --for=condition=Ready certificate/headlamp --timeout=5m &&
  kubectl -n headlamp rollout status deployment/headlamp --timeout=5m &&
  kubectl -n headlamp get service/headlamp-https
```

Open the [Nodes view](https://headlamp-trust.k8s-aux.simlun.se/c/trust/nodes)
and paste the token into the sign-in form.

```zsh
make -s --no-print-directory -C clusters/trust headlamp-login-token | pbcopy
```

After signing in, clear the clipboard and confirm the `trust` context
shows `trust-cp1`.

## Backup

Traefik terminates TLS at `10.10.0.210:443` and forwards HTTP to Headlamp.
If you haven't already, [check the served certificate](certificate-delivery.md#verify-both-https-certificates)
in a [Backup admin shell](backup.md#open-an-admin-shell).
Open [Backup Headlamp](https://headlamp-backup.k8s-aux.simlun.se/) and
paste the token into the sign-in form.

```zsh
make -s --no-print-directory -C clusters/backup headlamp-login-token | pbcopy
```

Sign in, clear the clipboard and confirm the `backup` context shows
`backup-cp1` and Garage workloads.

## CPU and memory metrics

Check that the [viewer](../clusters/common/helm/values/headlamp-viewer.yaml)
can list nodes and workloads and see CPU and memory on the Nodes page.
It must have no access to Secret contents or permission to change
workloads. The pod uses a separate account.

Both infrastructure roots install Metrics Server. If usage is missing,
run `kubectl top nodes` in the matching admin shell. Expect `trust-cp1`
or `backup-cp1`. Inspect the Metrics Server Deployment in `kube-system`
and the `v1beta1.metrics.k8s.io` APIService. The API server verifies
Metrics Server using cert-manager's CA bundle. Only the connection to
the kubelet skips certificate verification.

## Certificate renewal

On Trust, Headlamp v0.45.0 loads its TLS key pair at startup. After
cert-manager renews the Secret, restart `deployment/headlamp` in the
`headlamp` namespace and verify the LAN endpoint serves the renewed
certificate. Record the [first renewal check](../.worklog/todo/2-nice-to-have/verify-trust-headlamp-certificate-renewal.md) after deployment.

On Backup, Traefik reads the synced Secret directly. [Trace certificate
delivery](certificate-delivery.md) if it still serves the previous leaf.
