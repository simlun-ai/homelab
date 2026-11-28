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

Touch the YubiKey when prompted. The command requests a one-hour Kubernetes
token for `headlamp-viewer`, which uses the built-in `view` role and has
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

Trust's Metrics Server serves the in-cluster `metrics.k8s.io` API. Enable
the [Talos kubelet serving certificate setting](https://docs.siderolabs.com/kubernetes-guides/monitoring-and-observability/deploy-metrics-server)
on the installed node before applying the Metrics Server workload:

```sh
make -C clusters/trust kubelet-serving-certs-preview
make -C clusters/trust kubelet-serving-certs-apply
```

The preview should show only the kubelet serving certificate rotation setting.
The live patch uses Talos's no-reboot mode. Review the workload plan for two
new Helm releases, `kubelet-csr-approver` and `metrics-server`, then apply
through the Trust workload root. The approver checks node identity and
restricts requested names and addresses to the Trust node. Metrics Server
verifies the kubelet certificate, and cert-manager supplies the APIService
trust bundle.

```sh
make -C clusters/trust trust-kubectl KUBECTL_ARGS='top nodes'
```

Expect CPU and memory usage for `trust-cp1`, then refresh Headlamp's Nodes
page. If metrics are missing, check the `kubernetes.io/kubelet-serving`
CSRs and the `v1beta1.metrics.k8s.io` APIService. If a CSR remains pending,
inspect its signer, requesting node, DNS names, and IP addresses before
changing the approver configuration.
