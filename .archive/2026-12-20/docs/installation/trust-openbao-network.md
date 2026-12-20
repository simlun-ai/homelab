# Trust OpenBao listener migration

Archived on 2026-12-20 from the [runbook at `d8777a3`](https://github.com/simlun-ai/homelab/blob/d8777a396c269e03f9ca81a46a4c22c872048760/docs/installation/trust-openbao-network.md).
These excerpts describe the incremental rollout.

## Original upgrade

This upgrades the [initialized Trust OpenBao instance](../../../../docs/installation/trust-openbao-initialize.md)
on its existing Raft claim. OpenBao listens on pod IPv4 port 8200 and the
MetalLB Service exposes HTTPS on `10.10.0.200:443`. Raft's cluster listener
stays on loopback for the single replica. The chart adds a configuration
checksum to the pod template. The StatefulSet uses `OnDelete`, so the
operator explicitly replaces the old pod after applying. The replacement
starts sealed and joins the Service's ready endpoints after manual unseal.

## Plan, apply and results

From the reviewed homelab checkout root on the Trust operator workstation with the
YubiKey connected, confirm the server is initialized.

```sh
make -C clusters/trust openbao-status
```

Expect `Initialized: True. Sealed: False.` before proceeding. If the existing
server is sealed, use `make -C clusters/trust openbao-unseal` and confirm its
status again.

```sh
make -C clusters/trust tofu-workload-plan
```

Expect `0 to add, 1 to change, 0 to destroy`. The change is an in-place
update of `helm_release.openbao`.

```sh
make -C clusters/trust tofu-workload-apply
```

Confirm the same plan in the apply preview. Helm returns when the release
is submitted so the operator can unseal the replacement before readiness.

On 2026-11-21, the operator confirmed the listener upgrade plan showed
`0 to add, 1 to change, 0 to destroy`. The apply completed with
`0 added, 1 changed, 0 destroyed`. The replacement pod started at
revision `openbao-6999b88b66`, and the YubiKey unseal helper confirmed that
OpenBao was initialized and unsealed. From the operator workstation,
HTTPS through MetalLB at `10.10.0.200:443` returned HTTP 200 with
`initialized: true`, `sealed: false`, and `standby: false`. The probe verified
the production TLS hostname using an explicit IP override. After the local
A record was configured, UniFi resolver `10.10.0.1` and the workstation's
normal resolver both returned `10.10.0.200`. HTTPS without an IP override
returned HTTP 200 with OpenBao initialized, unsealed, and active. The
operator deferred Pi and Metal DNS and HTTPS checks until those client VLANs
are set up. The follow-up OpenTofu plan reported no changes. The operator
verified the encrypted workload state envelope at serial 2 and
[published the state](https://github.com/simlun-ai/homelab-opentofu-state/commit/b57bfc6c2d1f514be3c80de05bb399ec70d0694b).
