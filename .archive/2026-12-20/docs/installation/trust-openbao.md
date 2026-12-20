# Trust OpenBao rollout

Archived on 2026-12-20 from the [runbook at `d8777a3`](https://github.com/simlun-ai/homelab/blob/d8777a396c269e03f9ca81a46a4c22c872048760/docs/installation/trust-openbao.md).
These excerpts describe the incremental rollout.

## Original staging

Trust's first deployment bound the API to pod loopback while the operator
[initialized and unsealed OpenBao](../../../../docs/installation/trust-openbao-initialize.md). The
[network listener rollout](../../../../docs/installation/trust-openbao-network.md) enables service traffic
on the initialized Raft claim. The preparation and apply sections below record the staged deployment.
Use the network listener runbook for the current upgrade.

## Workstation validation

On 2026-11-21, the operator validated the workload configuration on the
Trust workstation. OpenTofu 1.13.9 verified the OpenBao 0.30.8 chart checksum,
initialized the locked Helm and Kubernetes providers, and reported a valid
configuration.

## Workload key enrollment

On 2026-11-21, the operator enrolled the workload state key and independently
recovered it with the YubiKey. The wrapped record was published to the private
records repository at `2e765b1` and pinned in the parent repository at
[`3512dbd`](https://github.com/simlun-ai/homelab/commit/3512dbd).

## OpenBao-only plan and apply

```sh
make -C clusters/trust tofu-workload-plan
```

Expect two additions on a fresh workload root, the `openbao` namespace and
the `openbao` Helm release. Review for zero changes and zero destroys.

```sh
make -C clusters/trust tofu-workload-apply
```

Review the preview again before confirming apply. Plan and apply recover the
workload state key and the Trust Talos identity.

On 2026-11-21, the operator confirmed the workload plan showed `2 to add,
0 to change, 0 to destroy` and the apply completed with `2 added, 0 changed,
0 destroyed`. The production-issuer Certificate reached `Ready`, the 10 GiB
`trust-zfs-retain` claim bound, and `openbao-0` ran on `trust-cp1` with zero
restarts. MetalLB assigned `10.10.0.200` for TCP 443. The EndpointSlice reported
`ready: false` and `serving: false`, as expected before initialization.
The operator confirmed a clean follow-up plan and verified the encrypted
workload state envelope at serial 1. The encrypted state was
[published](https://github.com/simlun-ai/homelab-opentofu-state/commit/3871097755a0b79987547db244c433054d23cc0f).

## Loopback verification

Check the certificate, claim, server process and Service using the existing
Trust admin flow. The pod runs but stays out of the Service's ready endpoints
at this stage because its listener binds to pod loopback.

```sh
make -C clusters/trust check-tools &&
  make python <<'PYTHON'
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import cluster_clients
from homelab.talos import bootstrap, config

bootstrap.harden()
kubeconfig = cluster_clients.get_kubeconfig("trust", Path("/dev/shm"))
kubectl = str(cluster_clients.CLUSTERS / "trust/bin/kubectl")
with config.memory_file(kubeconfig) as fd:
    base = [kubectl, "--kubeconfig", f"/proc/self/fd/{fd}", "-n", "openbao"]
    for command, timeout in (
        (["wait", "--for=condition=Ready", "certificate/openbao-api", "--timeout=600s"], 610),
        (["wait", "--for=jsonpath={.status.phase}=Bound",
          "pvc/data-openbao-0", "--timeout=120s"], 130),
        (["wait", "--for=jsonpath={.status.containerStatuses[0].state.running.startedAt}",
          "pod/openbao-0", "--timeout=120s"], 130),
        (["get", "pod/openbao-0", "pvc/data-openbao-0", "service/openbao-https", "-o", "wide"], 30),
        (["get", "endpointslice", "-l", "kubernetes.io/service-name=openbao-https", "-o", "yaml"], 30),
    ):
        subprocess.run([*base, *command], pass_fds=(fd,), check=True, timeout=timeout)
PYTHON
```

Expect a bound `trust-zfs-retain` claim, the pod on `trust-cp1`, the
Service's external IP `10.10.0.200` on TCP 443, and no ready endpoint.
Verify HTTPS using the [network listener runbook](../../../../docs/installation/trust-openbao-network.md).
