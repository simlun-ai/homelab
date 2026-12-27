# Coordinator sessions

The [main coordinator](../installation/01-main-coordinator.md) supports TLS
authorization, automatic certificate renewal and one-hour Trust KMS windows.

## Workstation authorization

Keep the YubiKey in the workstation laptop. Load the [repository-owned shared SSH key](../../runbooks/coordinator-ssh-key.md)
into the local agent and use the `administrator` account. SSH access and host-key verification must work independently
of Trust and OpenBao.

The coordinator starts with KMS locked and TLS disabled.

1. Verify the SSH host identity. Use the public manifest and the private
   checkout on the workstation for the Cloudflare token and Trust node key.
   Fetch wrapped ACME/TLS state and any [saved public certificate](encrypted-record-storage.md#production-public-certificate)
   from the coordinator for TLS authorization.
2. Validate identifiers and allowed golden-key generations against
   independently expected values before querying the token.
3. Prompt for touch for each required HMAC operation and prepare the
   authorized material in workstation memory.
4. Supply the DNS token and ACME state to the transient Certbot job
   over SSH. After saving the verified public chain, send one authorization
   request containing the [renewal inputs](#production-renewal-workspace).
   The coordinator prepares renewal and delivers the TLS key and chain
   to the listener through its local socket. The node key has a separate
   authorization and control socket.
5. After acknowledgement the workstation discards its secret material.
   SSH can disconnect and the token can be removed.

Never transmit the golden key or raw HMAC responses to the coordinator.
Keep secret payloads out of command arguments, persistent files, and logs.
Follow the [memory-only handling policy](security.md#secret-handling-boundary)
on both hosts. The exception for Certbot and its Cloudflare plugin on
`ups-aux` permits named secret files only inside a dedicated,
access-restricted tmpfs mount verified with `noswap`.
Check coordinator swap and core dump policy before reading credentials.
Remove the workspace when ACME authorization ends. Workstation and KMS
unlock secrets continue to use memory or streams.

## Separate lifetimes

| Material delivered | Lifetime |
| --- | --- |
| Unwrapped random 32-byte KMS keys for explicitly authorized Trust nodes | One-hour boot window. |
| TLS key and certificate chain | Listener process lifetime, subject to certificate validity. |
| Cloudflare token and ACME account secrets | Until [automatic renewal](#production-renewal-workspace) stops or TLS authorization ends. One job for staging and standalone recovery. |

Start the one-hour window on successful KMS activation, measured by the
coordinator's monotonic clock. Requests and retries do not extend it.
Expiry or explicit locking rejects further KMS operations and discards
all KMS secret material and copies that could recreate unlock authority.
Already unlocked volumes continue running.

Opening a new window requires fresh workstation/YubiKey authorization.
Coordinator restart or power loss discards all supplied secrets and
requires authorization again. SSH disconnection does not end a session.

The [storage policy](encrypted-record-storage.md#acme-state-replacement)
covers the wrapped identity, public certificate and archives. A same-key
renewal only changes the public chain.

## Production renewal workspace

[Automatic renewal](../../runbooks/trust-kms-cloudflare.md#automatic-renewal-on-ups-aux)
starts with every TLS authorization on `ups-aux`. Certbot decides when
the certificate is due.

The [root helper](../../scripts/trust_kms_renewal.py) accepts the recovered
production snapshot, Cloudflare token, email, listener instance ID and
wrapped record digest in one transient systemd job. It checks paging and core
dump protection before reading secrets. It verifies the active instance
and saved certificate, then verifies a dedicated root-only `noswap`
tmpfs before publishing a mode-0600 file at
`/run/trustkmsrenew/credentials.json`. This file contains plaintext
credentials. Never inspect it in logs or copy it to persistent storage.
No node unlock key, YubiKey response or wrapping key belongs there.

The job confirms the timer is active before activating TLS. It extracts
the TLS key from the authenticated workstation snapshot. The listener
receives only the key, public chain and expected instance. A failed
activation stops the mount. With KMS locked, fresh authorization can
restore missing renewal on an active listener using the same TLS key.

The [mount](../../support/ups/ansible/files/run-trustkmsrenew.mount)
is bound to the listener service. Explicit renewal stop, revocation,
restart, reboot and TLS expiry discard renewal credentials and stop
in-flight jobs. A restart cannot mount a new workspace without fresh
authorization. SSH disconnect and the end of the KMS boot window leave
TLS and the timer alone.

Twice daily the timer runs a single check. Each run restores a fresh
private Certbot tree on a separate `noswap` tmpfs, overlays the selected
public chain and verifies it. If production renewal is paused, the job
ends here. Otherwise it runs `certbot renew` without forcing issuance.
The [deploy hook](../../scripts/trust_kms_deploy_hook.py)
verifies the lineage, name, key, validity and trust chain inside the job.
The job checks the account and TLS keys again and returns only the public
chain. Logs, DNS credential file and work files disappear with that job.

The root helper verifies and atomically saves a changed chain before
requesting reload. The listener checks the instance, previous fingerprint,
current validity, key continuity and system trust. Only the public chain
crosses the reload socket. New handshakes use the new chain. The KMS
state and deadline are unchanged. Each check first reconciles the saved
and served leaf and verifies a fresh TLS connection, so a failed reload
can be retried without another issuance.

Before each attempt the supervisor removes the previous check result.
On success it records the listener instance, wrapped record digest,
stop generation and check mode in `/run/trustkmsrenew/last-check.json`.
The file disappears with the authorization. Smoke requires a successful
check under the current policy. A publication retry or an earlier
`verify-only` result cannot satisfy a `certbot` check.
The smoke probe reads those identifiers and checks the public chain and
live endpoint. It never opens `credentials.json` or takes the renewal
or storage lock.

## Operator controls

[Node authorization and explicit lock](../../runbooks/main-coordinator.md#enroll-and-authorize-the-trust-pi-kms-key)
use the local KMS control socket. Status reports readiness and remaining
time without secrets. Explicitly lock before replacing a boot window.
Discard results completed after lock or expiry. The window does not
authenticate network clients. The [trusted network boundary](../network.md#trust-kms-listener-admission)
still applies.

The [two-layer KMS design](helper-implementation.md#trust-kms-two-layers)
uses YubiKey-wrapped node KMS keys to support fresh Seal payloads and
existing Unseal payloads. Never give the coordinator raw HMAC responses or
indefinite KMS authority.

## TLS-only listener authorization

During [TLS authorization](../../runbooks/main-coordinator.md#authorize-tls),
the root helper sends the TLS key and public chain to the listener over
`/run/trust-kms/tls.sock`. Activation requires a matching daemon instance,
disabled TLS and locked KMS. An active listener accepts a verified
same-key reload without opening or extending a boot window. The socket
accepts only root and the service UID. Its request schema cannot supply
node keys. Public status includes the instance, TLS and KMS states,
endpoint, reload support, certificate fingerprint and expiry. It excludes PEMs.

The service retains TLS material in memory until exit or certificate invalidity.
It disables dumping and checks non-swappable/zram-only coordinator paging
before accepting private keys. It revalidates hostname, key and system trust
using anonymous memory descriptors containing public certificates only.
Certificate expiry or a clock rollback before validity closes the listener.
Restart clears authorization and requires new workstation/YubiKey delivery;
there is no automatic recovery of plaintext or wrapping authority. A lost
activation acknowledgment requires status inspection before retrying.

For an expired certificate, [recover over SSH](../../runbooks/trust-kms-cloudflare.md#check-an-existing-certificate)
before reauthorizing TLS.
