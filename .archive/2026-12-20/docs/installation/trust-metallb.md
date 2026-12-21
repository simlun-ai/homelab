# Trust MetalLB rollout

Archived on 2026-12-20 from the [runbook at `f79956c`](https://github.com/simlun-ai/homelab/blob/f79956ca9219249750bc6aea29d2876f0c8d4757/docs/installation/trust-metallb.md).
These excerpts describe the incremental rollout.

## Install from the operator workstation

Review the plan with the YubiKey connected.

```sh
git pull --ff-only &&
  make -C clusters/trust tofu-plan
```

On the existing Trust installation, expect three additions. They are the
`metallb-system` namespace, the `metallb` Helm release, and the
`trust-metallb-config` Helm release.

```sh
make -C clusters/trust tofu-apply
```

After apply, wait for the controller and speaker and confirm the Trust
pool and Layer 2 advertisement. This uses the existing Trust admin flow.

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
    base = [kubectl, "--kubeconfig", f"/proc/self/fd/{fd}", "-n", "metallb-system"]
    for resource in ("deployment/metallb-controller", "daemonset/metallb-speaker"):
        subprocess.run(
            [*base, "rollout", "status", resource, "--timeout=120s"],
            pass_fds=(fd,), check=True, timeout=130,
        )
    subprocess.run(
        [*base, "get", "pods", "-o", "wide"],
        pass_fds=(fd,), check=True, timeout=30,
    )
    subprocess.run(
        [*base, "get", "ipaddresspool/trust-services",
         "l2advertisement/trust-services", "-o", "yaml"],
        pass_fds=(fd,), check=True, timeout=30,
    )
PYTHON
```

Expect the speaker to be ready on `trust-cp1`, the pool to contain
`10.10.0.200-10.10.0.209` with `autoAssign: false`, and the advertisement to
reference that pool. Run a fresh plan and publish the encrypted state
following the [OpenTofu runbook](../../../../runbooks/trust-opentofu-bootstrap.md#3-validate-plan-and-install).

## Rollout record

On 2026-11-21, the operator confirmed `3 to add, 0 to change, 0 to destroy`
in the plan and `3 added, 0 changed, 0 destroyed` after apply for
[PR #47](https://github.com/simlun-ai/homelab/pull/47). The encrypted
infrastructure state was
[published](https://github.com/simlun-ai/homelab-opentofu-state/commit/1ca23c33c1578d0919fe47eabda72037f062602e).
The workload rollout will verify OpenBao's address assignment and HTTPS.
