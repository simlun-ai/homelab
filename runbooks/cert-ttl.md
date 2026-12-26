# Check TLS certificate lifetimes

From the repository root on the [prepared workstation](../README.md#workstation-setup),
run the command for one target on its LAN. The report is read-only. It
doesn't renew certificates, change listeners or open the KMS boot window.

| Target | Command | Access |
| --- | --- | --- |
| Main coordinator | `make -C support/ups cert-ttl HOST=ups-aux` | [Loaded SSH key](coordinator-ssh-key.md) and [matching ACME helpers](trust-kms-cloudflare.md) |
| Trust | `make -C clusters/trust cert-ttl` | [Trust admin shell](trust.md#open-an-admin-shell) or one YubiKey touch |
| Backup | `make -C clusters/backup cert-ttl` | [Backup admin shell](backup.md#open-an-admin-shell) or one YubiKey touch |

Use separate terminals for the two admin shells. Pi, Metal, `ups-pi` and
`ups-metal` reserve the same target and report that the inventory is
unconfigured. They make no connections.

## Read the report

The earliest expiry comes first. `NotBefore UTC` gives the date the
certificate became valid. The issuer may have backdated it slightly.
All dates use UTC. A dash means the value is unavailable.

`TTL` and `Renew in` count down to expiry and expected renewal. Both show
whole days (`3d`), hours below a day (`14h`) or minutes below an hour
(`35m`). Less than one minute appears as `<1m` and the exact deadline as
`now`. A minus sign marks elapsed time, for example `-2h`.

- **cert-manager** reads every namespace's `Certificate` objects. Validity
  comes from `status.notBefore` and `status.notAfter`, and renewal from
  [`status.renewalTime`](https://cert-manager.io/docs/reference/api-docs/#certificatestatus).
  An unscheduled certificate has no reported renewal time. Check a pending,
  overdue or unready certificate with `kubectl -n NAMESPACE describe certificate NAME`.
- **Backup imports** show the expiry of the local TLS Secret. Find the
  renewal date in the Trust report under the indicated publisher namespace
  and `endpoint`. Check [delivery](certificate-delivery.md) if the copies differ.
- **Certbot estimate** marks when the KMS certificate becomes eligible
  under [Certbot 4's default policy](https://github.com/certbot/certbot/blob/v4.0.0/certbot/certbot/_internal/storage.py#L923-L933).
  The estimate uses the last third of the actual lifetime, or the last half
  for lifetimes under ten days. With the [renewal units](trust-kms-cloudflare.md#automatic-renewal-on-ups-aux)
  installed, TLS authorization starts the timer. Run
  `make -C support/ups kms-renewal-status HOST=ups-aux` to see its next
  check and whether production renewal is paused. The estimate still
  appears if renewal is paused. Expect `last_check_mode` to be `certbot`
  after a successful check with renewal enabled.
- **Platform managed** and **CA** rows cover the Talos and Kubernetes API
  listeners and their authorities. No renewal date is inferred.

## Check discrepancies

The report compares the saved leaf with a new verified TLS connection
to the coordinator KMS, Trust's OpenBao, Zot, Headlamp and Backup KMS
adapter, and Backup's Headlamp and both Garage hosts. Matching copies
share a row. A separate `MISMATCH` row identifies the served copy.
If the saved leaf's validity dates disagree with cert-manager, the report
shows the saved dates and flags stale status. It omits the renewal date
until the dates agree.

On `ups-aux`, expect `KMS served` if only the listener has a certificate
and no separate public chain has been saved yet. After production
recovery, expect `KMS saved + served` when the two copies match. Check [coordinator status](trust-kms-cloudflare.md#check-an-existing-certificate)
if the saved status or listener is unavailable.

An expired certificate, mismatch, failed read or unready certificate
makes the command exit nonzero. Review the other rows even if a probe
failed. For a failed handshake, check DNS, connectivity and the certificate
chain. The report cannot verify a failed endpoint's expiry.

Coverage outside cert-manager follows the [configured endpoints](../scripts/cert_ttl.py)
and [certificate publishers](certificate-delivery.md#add-a-publisher).
It does not scan arbitrary Secrets or enumerate internal component and
client certificates outside these sources.
