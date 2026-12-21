# Operate the Trust OpenBao listener

[OpenBao](../clusters/trust/helm/values/workloads/openbao.yaml) listens on
`0.0.0.0:8200` in the pod. Raft cluster traffic stays on loopback.
[MetalLB](trust-metallb.md#use-the-address-when-deploying-openbao) exposes
HTTPS on `10.10.0.200:443` once the pod is ready. OpenBao reloads the
production TLS key pair on renewal.

## Wait for the replacement and unseal

Use this only for an initialized instance when a [workload apply](trust-openbao.md#plan-and-apply)
changes the `OnDelete` pod template. Confirm `make -C clusters/trust openbao-status`
reports initialized and unsealed. Check the current and desired revisions
in a [Trust admin shell](trust.md#open-an-admin-shell).

```zsh
kubectl -n openbao get statefulset/openbao -o custom-columns=ACTIVE:.status.currentRevision,DESIRED:.status.updateRevision
```

If a replacement is needed, allow for an outage until manual unseal.
The helper waits for the template, replaces only the inspected pod on its
existing Raft claim and waits for the new container to start.

```zsh
make -C clusters/trust openbao-restart &&
  make -C clusters/trust openbao-unseal
```

If replacement times out, inspect `kubectl -n openbao get pod/openbao-0`
before retrying. An already replaced, sealed pod only needs [unseal](trust-openbao-initialize.md#unseal-and-verify).

## Verify HTTPS and publish state

From the workstation, expect `10.10.0.200`, HTTP 200, `initialized: true`,
`sealed: false` and `standby: false`. Check the
[UI sign-in page](https://bao.k8s-aux.simlun.se/ui/) too.

```zsh
getent ahostsv4 bao.k8s-aux.simlun.se &&
  curl --fail --silent --show-error --noproxy '*' --max-time 10 --write-out '\nHTTP %{http_code}\n' \
    https://bao.k8s-aux.simlun.se/v1/sys/health
```

To isolate DNS failures, add `--resolve bao.k8s-aux.simlun.se:443:10.10.0.200`
to curl. This keeps TLS hostname verification enabled. Repeat from permitted
Pi and Metal clients once their VLANs are ready. On first installation,
continue with [R2 and snapshot access](trust-openbao-backup-operations.md#configure-the-backup-repository).
For an update, return to [workload verification](trust-openbao.md#verify-and-publish)
before publishing state.

## Sign in to the web UI

On the Trust operator workstation, use the YubiKey to issue a non-renewable
token with OpenBao's `root` policy and a one-hour lifetime. This token has
full access to Trust OpenBao.

```sh
make -s --no-print-directory -C clusters/trust openbao-ui-token | pbcopy
```

At [the OpenBao UI](https://bao.k8s-aux.simlun.se/ui/), choose **Token** and
paste the clipboard into the sign-in form. The command keeps the recovered
root token in memory and streams the temporary token to the clipboard.
