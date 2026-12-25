# Coordinator sessions

The [main coordinator](../installation/01-main-coordinator.md) supports TLS
authorization and one-hour Trust KMS windows. [Scheduled renewal and reload][coord-work] remain open.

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
   over SSH. Deliver TLS material and, separately, the authorized node key
   over SSH to the daemon through restricted local sockets.
5. The daemon acknowledges successful activation. The workstation
   discards its secret material; SSH can disconnect and the token can
   be removed.

Never transmit the golden key or raw HMAC responses to the coordinator.
Keep secret payloads out of command arguments, persistent files, and logs.
Follow the [memory-only handling policy](security.md#secret-handling-boundary)
on both hosts. The operator approved one exception on 2026-11-09 for Certbot
and its Cloudflare plugin on `ups-aux`. Their named secret files may exist
inside a dedicated, access-restricted tmpfs mount verified with `noswap`.
Check coordinator swap and core dump policy before reading credentials.
Remove the workspace when ACME authorization ends. Workstation and KMS
unlock secrets continue to use memory or streams.

## Separate lifetimes

| Material delivered | Lifetime |
| --- | --- |
| Unwrapped random 32-byte KMS keys for explicitly authorized Trust nodes | One-hour boot window. |
| TLS key and certificate chain | Listener process lifetime, subject to certificate validity. |
| Cloudflare token and ACME account secrets | Currently limited to the transient Certbot job on the coordinator. The [approved renewal workspace](#production-renewal-workspace) is planned. |

Start the one-hour window on successful KMS activation, measured by the
coordinator's monotonic clock. Requests and retries do not extend it.
Expiry or explicit locking rejects further KMS operations and discards
all KMS secret material and copies that could recreate unlock authority.
Already unlocked volumes continue running.

Opening a new window requires fresh workstation/YubiKey authorization.
Coordinator restart or power loss discards all supplied secrets and
requires authorization again. SSH disconnection does not end a session.

ACME/TLS ciphertext and archives stay on the coordinator. The workstation
retrieves and unwraps them in memory, then streams the result back over verified
SSH during authorization. The DNS token retains its private-repository recovery
copy. Lost coordinator state is explicitly recreated; it never implicitly
regenerates node KMS keys or Talos authority.

The deployed helpers save the verified production chain separately
without an additional YubiKey touch. Wrapping a newly generated private
key or updating a secret record requires fresh token operations. Never
retain HMAC responses or wrapping keys for unattended renewal.

## Production renewal workspace

The operator approved the following design for `ups-aux`.
[Implementation and deployment][coord-work] are pending. The deployed
Certbot job still removes its workspace on exit.

- After workstation authorization, the production Certbot configuration,
  ACME account key, TLS private key and Cloudflare token may remain in a
  dedicated root-only tmpfs for the lifetime of that TLS authorization.
  Verify `noswap`, coordinator paging and core dump protection before
  accepting secrets. Keep staging and standalone recovery workspaces
  limited to one job. Never place node unlock keys in the Certbot workspace.
- Bind the workspace to the authorized listener instance. If authorization
  fails or ends, including revocation, expiry or listener restart, stop
  renewal jobs and destroy the workspace. Require fresh workstation authorization
  before reuse. SSH disconnect and KMS window expiry leave TLS authorization
  intact. A timer must never recreate credentials on its own.
- A systemd timer will run a short-lived `certbot renew` job twice daily
  while authorized. Certbot decides when renewal is due. After successful
  renewal, a deploy hook will validate the hostname, chain, validity and
  key continuity, save the public chain and request a reload on the same
  listener instance. Keep the Cloudflare token and ACME account key out
  of the listener. Reload must preserve the KMS lock state and deadline.

## Operator controls

Provide status, open-boot-window, and lock-KMS operations. Status reports
readiness and remaining time without secrets. Locking KMS leaves
DNS/TLS/ACME operation and UPS management available.

The [2026-11-08 walkthrough](trust-bootstrap-kms.md#walkthrough-decisions-2026-11-08)
approved explicit lock before replacement authorization and discarding results
that complete after lock/expiry. The window still does not authenticate network
clients; the trusted-network boundary remains in effect.

The operator verified [node authorization and explicit lock](../../runbooks/main-coordinator.md#enroll-and-authorize-the-trust-pi-kms-key)
and observed a live window expire on 2026-11-16.

The [two-layer KMS design](helper-implementation.md#trust-kms-two-layers)
uses YubiKey-wrapped node KMS keys to support fresh Seal payloads and
existing Unseal payloads. Never give the coordinator raw HMAC responses or
indefinite KMS authority.

## TLS-only listener authorization

The [TLS authorization slice](../../runbooks/main-coordinator.md#authorize-and-verify-the-locked-tls-listener)
was deployed and verified on `ups-aux` on 2026-11-11. It recovers the
existing production record, verifies it, and streams only the TLS key/full chain
to the root SSH helper and the restricted `/run/trust-kms/tls.sock`. A captured
daemon instance must still match; TLS must be disabled and KMS locked. The
bounded request schema is separate from `open-boot-window`. It cannot supply
node keys or open KMS authority. Root and the service UID are the only accepted
local peers. Public status reports instance, TLS/KMS state, endpoint and public
certificate fingerprint/expiry, never PEMs.

The service retains TLS material in memory until exit or certificate invalidity.
It disables dumping and checks non-swappable/zram-only coordinator paging
before accepting private keys. It revalidates hostname, key and system trust
using anonymous memory descriptors containing public certificates only.
Certificate expiry or a clock rollback before validity closes the listener.
Restart clears authorization and requires new workstation/YubiKey delivery;
there is no automatic recovery of plaintext or wrapping authority. A lost
activation acknowledgment requires status inspection before retrying.

[Scheduled renewal and listener reload][coord-work] remain planned.
The [production recovery procedure](../../runbooks/trust-kms-cloudflare.md#check-an-existing-certificate)
still needs live verification when renewal is due and when the certificate
has expired.

[coord-work]: ../../.worklog/doing/automate-trust-coordinator-certificate-renewal.md
