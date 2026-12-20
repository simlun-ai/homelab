# Trust Zot rollout

Archived on 2026-12-20 from the [runbook at `d8777a3`](https://github.com/simlun-ai/homelab/blob/d8777a396c269e03f9ca81a46a4c22c872048760/docs/installation/trust-zot.md).
These excerpts describe the incremental rollout.

## Separate deployment

Confirm `10.10.0.201` is free, then point the UniFi internal DNS record
for `registry.k8s-aux.simlun.se` at it. Allow LAN access to TCP 443 and
keep the endpoint off the WAN.

From the homelab checkout root on the operator workstation:

```sh
make -C clusters/trust tofu-workload-plan
```

Expect a new namespace and Helm release for Zot. Apply the plan:

```sh
make -C clusters/trust tofu-workload-apply
```

The Zot pod waits for its certificate and the publisher verifier supplied by ESO.

## Image persistence

On 2026-11-22, Zot bound its retained ZFS claim, served HTTPS at
`10.10.0.201`, and rejected an anonymous upload with HTTP 401. Trust pulled
the ARM64 KMS adapter by digest with no pull credentials and imported it
successfully before and after a Zot pod replacement.
