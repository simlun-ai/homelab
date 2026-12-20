# Disposable Certbot staging rehearsal

The commands below record the original disposable test. The launcher and tools
are available in the [historical checkout](https://github.com/simlun-ai/homelab/tree/e56fa741dee44b267690b8ff82c646317442bac4).
For coordinator-local issuance and renewal, use the
[Trust KMS ACME runbook](../../../../../docs/installation/trust-kms-cloudflare.md).

## Verify public DNS

Record the current public DNS state before starting the rehearsal:

```sh
dig +short NS simlun.se
dig @1.1.1.1 _acme-challenge.kms.k8s-aux.simlun.se TXT +short
```

For a closer look during validation, query one of the authoritative
nameservers printed by the first command. Repeat the TXT query after the
rehearsal and confirm it has returned to the original state. Public resolver
caches can briefly retain the TXT value. If an interrupted run leaves a
record, remove only the confirmed rehearsal record in Cloudflare after
checking that no challenge is running.

## Run the staging rehearsal

This stage uses Let's Encrypt **staging** and discards the account and certificate
after the test. The systemd job creates a private, non-swappable tmpfs, checks
the effective mount and coordinator hardening before reading the token, and
routes Certbot's config, work and logs into the workspace. The job reports only
public progress and results. See the [approved coordinator exception](../../../../../docs/security/coordinator-sessions.md#workstation-authorization).

1. Complete coordinator hardening and load the shared SSH key. Install the
   APT-packaged Certbot and Cloudflare plugin and the staging launcher:

   ```sh
   make -C support/ups kms-acme-tools HOST=ups-aux
   ```

2. Run the staging issue and renewal test with your ACME contact email.
   The command reads the wrapped token created above by default.

   ```sh
   make -C support/ups kms-acme-rehearse HOST=ups-aux ACME_EMAIL=you@example.org
   ```

The workstation unwraps after a YubiKey touch and streams the token over
host-verified SSH. Expect a fresh staging certificate after renewal with the
same TLS public key, followed by workspace removal. A cached ACME authorization
may allow renewal without a second TXT write. The existing locked KMS service
continues to expose its local status socket throughout this test. Production
certificates, restart recovery, the renewal timer and the TCP listener
remain pending after the verified staging rehearsal.

The manual rehearsal disables Certbot's randomized renewal delay, which can
otherwise last up to eight minutes. Each Certbot operation has a 150-second
deadline; the systemd job has a six-minute limit. A failure identifies issuance
or renewal and reports a timeout, an exit status, or a launch failure. Certbot's
stdout/stderr remain suppressed; its private logs are removed with the
disposable RAM workspace. After updating the helper, rerun `kms-acme-tools`
before retrying `kms-acme-rehearse`.

## Verified staging result (2026-11-10)

The operator completed the rehearsal on `ups-aux` using the wrapped
`homelab-ups-aux-dns` token and contact email `acme@simlun.se`. The helper
reported successful staging issuance and renewal with the same TLS key,
followed by removal of the disposable ACME workspace. The subsequent command
`dig @1.1.1.1 _acme-challenge.kms.k8s-aux.simlun.se TXT +short` returned no
records. The earlier renewal failure was followed by a successful rerun after
[PR #23](https://github.com/simlun-ai/homelab/pull/23).

This acceptance covered the disposable staging test. The subsequent wrapped-state
and production initialization/recovery results are recorded below; scheduled
renewal and the TLS listener remain pending.
