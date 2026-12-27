# Trust bootstrap KMS contract

This contract covers Trust's independent KMS on `ups-aux`. The
[coordinator runbook](../../runbooks/main-coordinator.md) covers startup
and reauthorization. See [security policy](security.md#trust-bootstrap-kms)
and [coordinator sessions](coordinator-sessions.md) for credential handling.
The [OpenBao Transit adapter](security.md#talos-kms-adapter) serves dependent clusters.

## Existing decisions and dependencies

| Boundary | Approved requirement |
| --- | --- |
| Placement | Python gRPC service on `ups-aux` (`10.10.0.5`), independent of Trust/OpenBao. UPS management remains available while KMS is locked. |
| Authority | Random 32-byte KMS key per Trust node, wrapped as `homelab-wrap-v1`. This is separate from the Talos bootstrap CA bundle. |
| Authorization | Workstation YubiKey touch; verified SSH to `administrator`; plaintext streamed to a restricted local daemon socket. Never send golden-key material or raw HMAC responses. |
| Lifetime | One hour from KMS activation, independent of traffic and SSH. [TLS and renewal credentials](coordinator-sessions.md#separate-lifetimes) have separate lifetimes. |
| Payload protection | Fresh salt and nonce per Seal, HKDF-SHA-256, AES-256-GCM; authenticated `homelab-kms-v1` envelope retained by Talos in LUKS metadata. |
| Network trust | Server-authenticated TLS with a public certificate. The trusted network is the client-admission boundary; UUIDs are not credentials. |
| Cold start | Independent networking, DNS and public NTP before TLS and encrypted STATE unlock; Internet/time are accepted dependencies. |
| Recovery | Preserve existing node KMS keys and generations; never replace a missing key automatically. See [coordinator replacement requirements](#independent-coordinator-loss-recovery-gate). |

## Pinned Talos interface

The Trust pin uses Talos `v1.14.6` with `kms-client v0.2.0`.

- `sidero.kms.KMSService` has unary `Seal` and `Unseal` RPCs.
- Both accept `Request { string node_uuid = 1; bytes data = 2; }` and return
  `Response { bytes data = 1; }`. There is no volume ID or authentication field.
- During new key creation Talos generates 32 random bytes and sends those bytes
  to Seal. It stores the returned opaque bytes as `sealedData` in its LUKS token.
- During unlock it sends that stored value to Unseal. Talos Base64-encodes the
  returned raw unlock bytes when constructing the LUKS key. The service must
  return the original 32 bytes, not a Base64 string or a new random value.
- Each NewKey/GetKey operation has a ten-second context timeout.
  See [readiness and admission](#readiness-tls-and-admission-behavior).
- The client configures server TLS trust through Talos's root store and supplies
  no client certificate. Endpoint parsing defaults a bare address to `grpc://`,
  which is insecure. Require an explicit `https://<certificate-name>:<port>`
  endpoint for the deployed gRPC-over-TLS service.

Sources: [Talos dependency](https://github.com/siderolabs/talos/blob/v1.14.6/go.mod),
[client and LUKS token handling](https://github.com/siderolabs/talos/blob/v1.14.6/internal/pkg/encryption/keys/kms.go),
[endpoint parser](https://github.com/siderolabs/talos/blob/v1.14.6/internal/pkg/endpoint/endpoint.go),
[protocol](https://github.com/siderolabs/kms-client/blob/v0.2.0/api/kms/kms.proto).
Recheck these sources when the Trust Talos pin changes.

## Node registration and records

The [registered Trust Pi](../inventory.md#trust) uses hardware UUID
`00d03115-0000-0000-1000-000089261f6e`. Read it with the pinned Talos
client on the actual board. Recheck it after firmware changes, reinstall
or disk replacement. Do not infer it from the hostname, IP address,
MAC address or Raspberry Pi serial.

The wrapped key context is `homelab/v1/trust/kms/trust-cp1/r1` and its record
is `secrets/wrapped/trust-cp1-kms-r1.json`. See the
[enrollment runbook](../../runbooks/main-coordinator.md#enroll-and-authorize-the-trust-pi-kms-key).

Non-secret coordinator configuration maps a canonical UUID to explicitly allowed
key IDs and one active Seal generation. Parse UUID text to canonical lowercase
hyphenated form; reject malformed or nil UUIDs. Normalize the request UUID before
lookup and envelope comparison. Do not treat UUID knowledge as proof of origin.
No default node, first-match key, remote key fetch, or fallback generation.

Ciphertext deployment follows [encrypted-record storage](encrypted-record-storage.md#coordinator-deployment).
Keep the selected configuration and records locally; boot must not fetch GitHub.
Unseal selects only the exact configured generation named by its envelope.
Retain older generations while surviving disks or retained recovery material
need them; authorization must explicitly include any such generation.

## `homelab-kms-v1` envelope

Response `data` from Seal is UTF-8 JSON with exactly these seven fields:

| Field | Type and validation |
| --- | --- |
| `format` | String, exactly `homelab-kms-v1`. |
| `node_uuid` | Canonical registered UUID, equal to the normalized request UUID. |
| `key_id` | Exact allowed full wrapped-key context, identifying its generation. |
| `salt` | Canonical standard Base64 of 32 fresh random bytes. |
| `nonce` | Canonical standard Base64 of 12 fresh random bytes. |
| `ciphertext` | Canonical standard Base64 of 32 ciphertext bytes plus the 16-byte GCM tag. |
| `encoding` | String, exactly `raw-32`, documenting the pinned client's input size. |

Implemented derivation: HKDF-SHA-256 with length 32, the unwrapped node KMS key as
input key material, the decoded salt, and info equal to the ASCII encodings of
`homelab-kms-v1`, canonical UUID and full key ID joined by single NUL bytes.
The six fields other than `ciphertext` are the authenticated header. Encode that
header as sorted-key, compact, ASCII JSON with no whitespace for AES-GCM AAD;
all permitted values are strings in restricted ASCII alphabets. The fixed public
vector in `tests/kms_vector.py` covers the HKDF input/output, AAD and full envelope;
it was computed separately using stdlib HMAC and PyCryptodome 3.23.0 AES-GCM,
then checked against the runtime cryptography implementation. PyCryptodome is
not a runtime or CI dependency. Key IDs are limited to 256 ASCII characters
and the `homelab/v1/trust/kms/<node-id>/r<generation>` namespace.
Outer JSON whitespace does not change the reconstructed AAD. Authentication
does not prevent replay of an older valid envelope; the existing
[rotation/rollback policy](rotation-and-rollback.md) still applies.

Seal accepts exactly 32 raw bytes, encrypts them and returns the envelope.
Unseal validates size, unique field names, exact field set, string types,
canonical Base64, format, encoding, node and allowed key generation before
performing decryption. Reject aliases, extra fields, trailing JSON data,
invalid tags and plaintext of any length other than 32. Never fall back to
`homelab-wrap-v1`, another node, another generation, or generated plaintext.

The service checks the 4 KiB envelope limit before JSON decoding.
The transport has an 8 KiB gRPC message limit. The Pi must complete
each operation within the Talos timeout.
Do not log request, response, envelope or decrypted payload bytes.
Errors expose only static codes.

## Local authorization protocol and process boundary

Keep status, activation and lock off the network KMS API. Use a fixed coordinator
SSH command backed by a Unix stream socket owned by the service, with a dedicated
authorized local group, mode `0660`, and a protected parent directory.
The [service](../../support/ups/ansible/files/trust-kms.service) runs as
`trust-kms`. Its [control sockets](../../scripts/trust_kms_service.py)
accept only root and the service UID. A network caller cannot activate a session.

The [KMS control socket](../../scripts/homelab/trust_kms/control.py)
accepts one UTF-8 JSON request per connection with a four-byte unsigned
big-endian length and a 16 KiB limit. It rejects duplicate or unknown
fields and incomplete or oversized frames. Each request carries
`protocol: 1` and an `action`. SSH arguments contain only the public action.
Stream key material over stdin. Keep it out of shell evaluation,
arguments, environment variables, named files and output.

- `status` returns the protocol version, instance, state, request and
  session IDs, remaining seconds and authorized node/key pairs.
- `open-boot-window` requires `expected_instance`, a fresh `request_id`
  and a bounded list of `grants`. Each grant contains `node_uuid`,
  `key_id` and the canonical Base64 `key` encoding exactly 32 bytes.
  Validate the entire batch against local mappings before activation.
  Acknowledgment returns the public session ID, accepted IDs and lifetime.
- `lock-KMS` invalidates the session and pending operations. Acknowledgment
  confirms worker exit and blocks further KMS release.

The workstation checks identifiers and root generations against independent
local configuration. [TLS authorization](coordinator-sessions.md#tls-only-listener-authorization)
uses a separate peer-restricted socket and cannot open a KMS window.

The service rejects a second activation during a window. To replace one,
lock and authorize again with a fresh touch. After a lost acknowledgment,
query status using the request and session IDs. Explicitly lock if uncertain.
Retries never reset the deadline. Restart changes the daemon instance ID
and clears authority. This protocol assumes a trusted administrator and
coordinator root account.

The daemon starts without a worker or node keys. A disposable worker holds
node keys for one boot window. Lock, expiry or restart kills the worker,
cancels in-flight RPCs and invalidates the session epoch. The daemon
discards late results but cannot recall bytes already released. A failed
worker cannot restart from cached keys. UPS processes and the
[renewal workspace](coordinator-sessions.md#production-renewal-workspace)
operate independently of the boot window.

## Readiness, TLS and admission behavior

| Condition | Required behavior |
| --- | --- |
| Coordinator cold start | UPS and SSH/status available independently. KMS locked. Restore local ciphertext/configuration and verify time/network readiness. |
| TLS material absent or certificate invalid | No plaintext listener or verification bypass. Authorize service secrets over independently verified SSH, obtain/renew a public certificate, then expose TLS. |
| TLS ready, KMS locked/expired | TLS/status may remain available; Seal and Unseal return `FAILED_PRECONDITION` without secret output. |
| Unknown/unapproved UUID or key generation | `PERMISSION_DENIED`; no key generation or alternative-key search. |
| Malformed frame/envelope, wrong input size or invalid tag | Static `INVALID_ARGUMENT`; no parser/decryption details. |
| Capacity exhausted or worker unavailable | `RESOURCE_EXHAUSTED` or `UNAVAILABLE`; bounded failure, no plaintext fallback. |
| SSH disconnect after acknowledged activation | Window continues to its original deadline; workstation/token may disconnect. |
| Lock, expiry, worker/daemon restart, coordinator power loss | Pending operations invalidated; fresh workstation/YubiKey authorization required. Already unlocked volumes keep running. |
| Trust reboots after expiry | Unlock cannot succeed until a fresh window is authorized with the same retained node key. |

The [KMS endpoint](../network.md#trust-kms-endpoint-readiness) requires
a trusted full chain with a matching DNS name. Boot networking must
supply the static address, DNS and time before `STATE` opens. Initial
issuance and [certificate recovery](../../runbooks/trust-kms-cloudflare.md#production-certificate-provisioning-and-recovery)
require verified SSH and independent DNS and ACME access. They work
without an active KMS TLS listener.

The [host firewall](../network.md#trust-kms-listener-admission) restricts
connections to the Trust Pi and management networks. Source IP and UUID
cannot prevent impersonation inside the trusted network. The daemon
uses a dedicated UID and bind capability.

## Independent coordinator-loss recovery gate

Coordinator replacement requires [independent recovery material](../backup-and-restore.md#independent-recovery-material),
including the configuration, compatible offline helpers, credentials
and original wrapped node key generations. Confirm access to these
before taking a working coordinator offline. Recovery cannot depend on
OpenBao, unlocked Trust storage or plaintext workstation files.

The [replacement procedure](../../runbooks/main-coordinator.md#replace-a-card-or-update-the-service)
requires independent verification of the replacement SSH host identity,
a trusted TLS certificate and workstation authorization for the **same**
registered node and key generation. LUKS metadata must still contain the
corresponding sealed payloads. A new node key or Talos bootstrap bundle
cannot recover a lost KMS key. Establish [proof of recovery](recovery-procedures.md#required-scenarios)
before relying on a replacement.

## Implemented software core and its limits

The [service code](../../scripts/homelab/trust_kms/) implements the
envelope codec and thread-safe session state machine. The shared
homelab-hsm library wraps stored node keys. Integration tests use
a public fake responder.

Install the workstation packages online and run the helper tests offline.

```sh
make python-tools
make python-test
```

The `helpers` CI target discovers these tests automatically, alongside
parent lint and strict type checking. Fixed vectors, malformed input/tampering,
independent payloads, explicit generation admission, atomic activation, lost
acknowledgment/status lookup, expiry/lock/restart and late-result races use only
public disposable keys and controlled clocks. The transport must handle
independent STATE and EPHEMERAL payloads with the same node key and
reject the wrong hostname, an untrusted chain and expired certificates.

Session limits: 16 registered nodes, 8 configured generations per node, 64 grants
per activation, 8 in-flight operations and 1024 accepted activation request IDs
per daemon instance. IDs remain remembered after expiry/lock, so replay cannot
reopen a window. Hitting the request-ID bound rejects activation until an explicit
restart changes the daemon instance; it does not evict IDs and enable replay.
Unknown configured-but-unloaded generations are denied without searching other
keys. Clock failure, non-finite values or regression clears retained authority.

The session core trusts its local caller. Peer authentication and YubiKey
touch happen outside the core. It checks deadlines using Linux
`CLOCK_BOOTTIME` by default, so suspend time counts and wall-clock
corrections cannot extend the window. The [daemon](../../scripts/homelab/trust_kms/daemon.py)
polls for expiry even without traffic and terminates the key worker on lock
or expiry. The [gRPC serializer](../../scripts/homelab/trust_kms/transport.py)
checks the session epoch and deadline again before releasing a response.

Clearing dictionaries drops the model's retained key references. Caller-owned
keys and in-flight crypto copies may still exist until their owners release
them. Python does not promise physical erasure.

## Disposable loopback transport

The [helper rehearsal](../../support/hsm/README.md#trust-kms-loopback-rehearsal)
runs the Talos Seal and Unseal RPCs over verified TLS on a loopback listener.
The harness activates the existing in-process session directly using disposable
inputs and advances a controlled clock to exercise expiry. It checks locked and
expired requests, a successful round trip, request bounds, static error codes,
and certificate trust. The handler checks the session epoch before returning
the encoded response to gRPC.

The same target also rehearses a supervised key worker. The supervisor
passes the grant over a private process pipe and retains public window metadata.
The worker disables process dumps before receiving keys and requests a Linux
parent-death signal. Lock invalidates the epoch, kills the worker and waits for
it to exit before acknowledging. An idle expiry check or worker exit also clears
the window. A response from an old epoch is rejected at gRPC serialization.

The test uses the [local control protocol](#local-authorization-protocol-and-process-boundary)
with a disposable certificate, public fixture keys and a controlled clock.
The supervisor stores a successful request ID before acknowledging it.
A retry cannot open another window. See the [installation guide](../installation/01-main-coordinator.md#stage-the-locked-service)
for the live service.
