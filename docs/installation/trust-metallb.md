# Trust MetalLB and OpenBao's service address

The [Trust infrastructure apply](../../runbooks/trust-opentofu-bootstrap.md#3-validate-plan-and-install)
installs MetalLB and the `trust-services` pool. Its [native speaker](../../clusters/trust/helm/values/infrastructure/metallb.yaml)
uses host networking and advertises from `trust-cp1` even with the
control-plane exclusion label. Verify the [pool and Layer 2 advertisement](../../runbooks/trust-opentofu-bootstrap.md#4-verify-and-publish)
before assigning [VLAN 10 addresses](../network.md#kubernetes-networking).

## Use the address when deploying OpenBao

Before first deployment, confirm `10.10.0.200` is free. The [OpenBao workload](trust-openbao.md)
requests it with `metallb.io/loadBalancerIPs: "10.10.0.200"` on the TCP 443
`LoadBalancer` Service. Check assignment with the command below in a
[Trust admin shell](02-trust.md#open-an-admin-shell). MetalLB advertises
the address once the Service has a ready endpoint.

```zsh
kubectl -n openbao get service/openbao-https
```

In UniFi point `bao.k8s-aux.simlun.se` to `10.10.0.200` and allow TCP 443
from Pi and Metal clients and their coordinators. Verify [DNS and production
HTTPS](trust-openbao-network.md#verify-https-and-publish-state) from each
[client network](../network.md#openbao-client-access), including Backup
and `ups-aux` on VLAN 10. Pi and Metal client checks remain deferred.
