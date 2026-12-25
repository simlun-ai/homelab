# Security

**YubiKey foundation verified; [service recovery drills][recovery-work] remain open.** Initial token programming, cross-token/software checks and independent replica retrieval passed on 2026-11-04; [step 00](../installation/00-yubikey-setup.md) describes the checks.

## Secret-handling boundary

Helpers must never commit plaintext secrets, golden-key material, HMAC responses, or derived keys, or explicitly write them to workstation disk, including ignored files, temporary files, caches, shell history, logs, saved plans, local state, and crash dumps. Use process memory or streams; account for subprocesses and failure paths.

**Workstation swap decision (2026-11-07):** Secret-handling processes may use
swap only when every active area is verified as RAM-only zram without writeback,
or an active plain dm-crypt mapping matching a root-owned, writable only by root user/group
`/etc/crypttab` entry with a random key source (`/dev/urandom` or `/dev/random`).
This permits encrypted OS paging; it does not permit applications to write
plaintext files, caches or logs. Unprotected or unverified swap, including swap
files and persistent-key configurations not covered by this check, is rejected.
No swap is also accepted. Never hibernate while secrets are resident.

The shared `homelab_secrets.swap.require_safe_swap()` check runs before secret
operations in HSM CLI hardening and Trust's helper. It checks `/proc/swaps`,
active sysfs mapping identity/backing devices and crypttab configuration without
root execution, key access or `dmsetup table`. It trusts normal activation by
the root-controlled OS: these checks cannot prove which key was used to open an
existing mapping, prevent later privileged reconfiguration, or protect against a
compromised running host. Containers/VMs must expose enough evidence for every
relevant paging layer; unreadable or incomplete evidence fails closed. Core dump,
logging and explicit-file restrictions remain in force. Coordinator hosts retain
their stricter [RAM-only policy](coordinator-hardening.md).

[Step 00](../installation/00-yubikey-setup.md) runs inside the offline level1vault live OS. Its environment policy belongs to level1vault. Helpers disable core dumps and keep decrypted keys in memory or streams. Apply the memory and paging checks above to the workstation and its containers during OpenBao recovery.

Authenticated `homelab-wrap-v1` credential records may be committed and persisted on workstation disk, and consuming hosts under the [encrypted-record storage policy](encrypted-record-storage.md). Decryption remains memory-only.

Public challenges, secret references, and protocol metadata may be committed. HMAC responses, derived values, golden-key material, and plaintext credentials or unseal/recovery material are secret. Keep them out of documentation, fixtures, and test output.

Encrypted persistence in cluster services, remote state, and backups is allowed, including protected Talos state, appropriately encrypted Kubernetes secret storage, and OpenBao storage. Transport must not stage decrypted secrets or OpenBao snapshots on workstation disk. The separately held offline golden-key record is encrypted by pass inside level1vault's encrypted workspace, outside these code and wrapped-record repositories.

Trust's offline configuration rehearsal supplies native Talos inputs using
private anonymous `memfd` descriptors with write/grow/shrink seals and close-on-exec,
inheriting only the required descriptors into each child. Output stays in bounded
pipes/process memory. This avoids named plaintext files and a separate mounted
workspace for that workflow; approved OS paging and existing dump/hibernation
restrictions still apply. Python memory copies are not guaranteed zeroizable.

## Core-secret foundation

**Decision:** The **20-byte golden key** held in the four [inventory YubiKeys](../inventory.md#security-keys) is the root of trust for **all homelab secrets**, through **OTP HMAC-SHA1 challenge-response**. Secrets are derived from its responses, wrapped under response-derived keys, or protected by OpenBao, whose unseal material is wrapped under this foundation. Generated or externally issued secrets are not necessarily deterministic derivatives of the golden key.

We treat the YubiKeys as **mini hardware security modules (HSMs)** for the homelab: they hold the golden key and perform HMAC-SHA1 challenge-response on-device, with physical touch required.

- Program all four with the same **golden key** and challenge-processing settings: identical effective challenge bytes must produce identical responses.
- Require physical touch for every hardware challenge-response operation.
- Keep the tokens at four separate locations.
- Keep the golden key separately offline for replacement-token programming and software recovery.
- Use OTP slot 2 under the [approved setup](yubikey-setup.md). Inspect before programming. Overwriting occupied slot 2 requires [explicit replacement confirmation](../../runbooks/yubikey-setup.md#verify-or-replace-an-occupied-slot). Preserve slot 1.

These are interchangeable copies of one HMAC secret, providing location redundancy rather than a multi-token threshold. OpenBao uses the [approved one-share, threshold-one Shamir design](openbao-unseal.md).

Verify programming/query tools and matching behavior on every actual device, including older Standard models; one modern CLI may not support all models.

## Golden key and software recovery

Generate the golden key once with suitable randomness and handle it only in memory during programming. Never display, log, or export it to the checkout. The generator emits it only to a pipe for encrypted storage.

The offline record enables replacement tokens and software recovery. The fallback must reproduce the exact effective challenge bytes, HMAC-SHA1 operation, and subsequent derivation/unwrap steps. It cannot enforce touch: possession of the golden key gives access to the entire foundation.

Store golden-key generations in the existing air-gapped, replicated Level 1 Password Management system under the [custody policy](golden-key-custody.md). Loading a key into a recovery workstation must follow the memory-only rule; initial replica retrieval and token verification passed; [service recovery drills][recovery-work] remain separate.

## Challenges, derivation, and wrapped credentials

Use HKDF-SHA-256 and AES-256-GCM for direct YubiKey wrapping with the
`homelab-wrap-v1` JSON record below. The [YubiKey security model](yubikey.md)
defines identifiers and challenges. All four devices passed
[step 00](../installation/00-yubikey-setup.md) with the
[approved slot 2 settings](yubikey-setup.md).

### Derivation and encryption

Use the raw 20-byte HMAC-SHA1 response as HKDF input; decode any tool's hexadecimal output first. For each encryption, generate a fresh 32-byte salt and 12-byte nonce using the operating system's cryptographic RNG. Both are public. Never reuse an AES-GCM key/nonce pair.

```text
response = YubiKey(challenge(key_id))
info = ASCII("homelab-wrap-v1") || NUL || ASCII(root_key) || NUL || ASCII(key_id)
wrapping_key = HKDF-SHA-256(input=response, salt=salt, info=info, length=32)
header = record without ciphertext
aad = UTF8(JCS(header))
ciphertext = AES-256-GCM.encrypt(wrapping_key, nonce, secret_bytes, aad)
```

`||` means byte concatenation; `NUL` is one zero byte. Use full HKDF extract-and-expand. JCS is RFC 8785 JSON canonicalization. Encrypt the credential's native bytes directly and retain the full 16-byte authentication tag, appended to the ciphertext.

A fresh salt derives a new wrapping key for each encryption of a credential. The protocol label, golden-key generation, and complete identifier in `info` separate contexts. A 32-byte output does not increase the entropy of the 160-bit foundation.

### Encrypted record

Illustrative placeholders, not an actual encrypted record:

```json
{
  "format": "homelab-wrap-v1",
  "root_key": "golden-1",
  "key_id": "homelab/v1/support-trust-backup/dns-api/cloudflare/r1",
  "revision": 1,
  "salt": "<base64: 32 bytes>",
  "nonce": "<base64: 12 bytes>",
  "ciphertext": "<base64: ciphertext followed by 16-byte tag>"
}
```

The format fixes the algorithms, sizes and encodings. `root_key` is a public
golden-key generation label using lowercase ASCII letters, digits and hyphens.
`key_id` follows the [identifier format](yubikey.md#identifier-and-challenge-format).
`revision` is an integer from 1 through 9007199254740991. Binary fields use
canonical padded standard Base64 without whitespace. Authenticate all six
header fields using their JCS representation.

The caller supplies the expected `key_id` and allowed root generation independently of the record. Validate them before querying the token. Reject unknown formats, missing/extra/duplicate fields, invalid types/encodings/lengths, and authentication failures; release plaintext only after successful authentication. The initial helper caps plaintext at 1 MiB, encoded records at 2 MiB, identifiers at 1,024 ASCII characters, and root-generation labels at 64 characters.

### Updates, rotation, and recovery

- Updating or rewrapping a record increments `revision` and generates fresh salt and nonce. The identifier's `r1` suffix tracks the wrapping-context generation separately.
- Changing `r1` to `r2` changes the HMAC response. Every token holding the same golden key can calculate either; revoking a lost token requires replacing that shared key, rewrapping records, and rotating underlying credentials where old records could expose them.
- Authentication does not prevent replay of an older valid record. Track revisions and explicitly select records during recovery under the [rotation policy](rotation-and-rollback.md). [Strong rollback enforcement][recovery-work] through independently trusted revision or digest state is deferred to [future improvements](../future.md).
- Preserve the root generation, exact identifier, encrypted record, and any trusted freshness metadata needed for each retained disk or backup. HMAC cannot reconstruct externally issued credentials or OpenBao-generated material. Independent-access requirements belong in [backup-and-restore.md](../backup-and-restore.md#independent-recovery-material).
- Keep responses and derived keys within their authorized memory-only lifetime. KMS expiry must discard both, including copies that could recreate wrapping authority.

The initial helper uses Python `cryptography`'s HKDF and AESGCM APIs. Its validated header contains only restricted ASCII strings and integers within the exact JSON range, so sorted compact JSON provides RFC 8785 canonicalization for this schema. Package pins and offline installation belong to homelab-hsm; [step 00](../installation/00-yubikey-setup.md) documents their use. Before production use, verify disposable test vectors, matching behavior across all four tokens and the software fallback, malformed/tampered records, identifier substitution, rotation, and memory handling. Never use or publish real golden-key responses as test vectors.

Challenge-response needs helper logic; it is not native ZFS unlock integration or an OpenBao seal mechanism. OpenPGP and PKCS#11 are outside the chosen foundation.

## Trust and runtime secret delivery

[Trust's independent bootstrap](../clusters.md#trust) requires manual secret supply. Manual disk unlock and OpenBao unseal are acceptable during operator-controlled startup.

Trust workloads that start after unseal can receive [OpenBao-managed
credentials](../../runbooks/workload-secrets.md) from External
Secrets Operator. Keep the bootstrap and recovery inputs for OpenBao and
its supporting services independently available.

Trust's [inventory policies](../../runbooks/workload-secrets.md#inventory-policies)
use exact paths from the public declarations. Issue a five-minute batch
token without the default policy for each check or seed. Keep checks
read-only and limit seed value reads to declared derivation sources.

The [Backup reader bootstrap](../../runbooks/workload-secrets.md#backup-eso-reader-access)
uses a dedicated [JWT mount](https://openbao.org/docs/auth/jwt/) with reviewed
public keys and issuer `https://10.10.0.15:6443`. Bind each role to the
service account subject and its own audience. Grant token self-lookup and
read access to the listed KV v2 data paths only. Issue five-minute batch
tokens with the default policy disabled. Local JWT validation can accept
previously issued tokens until expiry even after service account removal.
Reconcile the role and policy when revoking access.

Application/service secrets are fetched from OpenBao; dependent clusters use External Secrets Operator where applicable. A helper on the workstation queries a YubiKey with touch, derives the wrapping key, unwraps the required unseal material, and unseals OpenBao entirely in memory. This is operator-driven unseal, not native YubiKey auto-unseal. The wrapping format is defined above; see the [operator runbooks](../../runbooks/README.md) for application-specific integrations. Wrapped credential records are stored under the [encrypted-record storage policy](encrypted-record-storage.md).

Touch is required when querying a token, not for each scheduled backup. Runtime credentials may be provisioned at setup and held securely server-side; backup-job authentication and lifecycle belong in [backup-and-restore.md](../backup-and-restore.md#openbao-online-backups).

## Talos administration credentials

The wrapped Talos bootstrap bundle is the durable Talos recovery authority.
Recover it with YubiKey authorization and issue fresh client credentials from
the existing Talos CA; do not create a separately wrapped `talosconfig` record
or implicitly replace the cluster identity. The [shared issuer](../../scripts/homelab/talos/credentials.py)
signs and verifies **eight-hour** `os:admin` clients locally for Trust and Backup.
Standalone commands require YubiKey authorization each time and hold the
client in protected memory only for the operation. Previously issued
clients retain their original expiry. The verifier checks the exact UTC
validity interval in the client certificate because `talosctl config info`
reports only the expiry date.

**Pinned-tool findings:** `talosctl gen config --with-secrets` supports offline
administration credential recovery, but its generated client certificates use
the native one-year default and offer no TTL flag. These are not the selected
routine credential policy. The native `gen csr` / `gen crt --hours 8` path
supports offline signing with the existing Talos CA. Conversely,
`config new --crt-ttl 8h` calls a running node's API; it cannot provide
independent offline recovery.

The CSR/signing commands require named key/certificate paths and write named
outputs. The protected issuer now uses an opened tmpfs directory verified through its
mount ID, an operator-owned 0700 workspace and inherited directory descriptors.
Native child home/temp paths remain in that workspace, with umask 077, a 1 MiB
per-file limit and a seven-file private regular-file allowlist checked after each
command. Approved OS paging, dump suppression and handled-failure cleanup
remain required. SIGKILL/crashes can leave private RAM files; printed workspace
paths support manual cleanup. Never substitute an ordinary temporary directory. The existing sealed-descriptor configuration rehearsal
does not implement this named-file workflow or verify client expiry.

### Trust administration credentials

[Offline CI](../../ci/README.md) exercises the protected signing path with
a disposable Talos CA, real wrapping code and a public fake responder. It
checks bundle recovery, native machine validation and reissuance of eight-hour
clients from the same authority. The operator tested the earlier 24-hour
workflow with a physical YubiKey on 2026-11-08.

The [administration inspection wrapper](../../clusters/trust/README.md#administration-client-inspection)
requires the initialized private repository, recovers the existing production
record and prints only public metadata. It never creates a missing identity.
Production bundle recovery and live-node authentication were verified on Trust. See [native signing](https://github.com/siderolabs/talos/blob/v1.14.6/cmd/talosctl/cmd/mgmt/gen/crt.go)
and [online client issuance](https://github.com/siderolabs/talos/blob/v1.14.6/cmd/talosctl/cmd/talos/config.go).

## Kubernetes admin certificates

The [Trust](../../clusters/trust/talos/patches/cluster/admin-kubeconfig.yaml)
and [Backup](../../clusters/backup/talos/patches/cluster/admin-kubeconfig.yaml)
patches set `cluster.adminKubeconfig.certLifetime` to **eight hours**.
On 2026-12-16 the [Trust](../../runbooks/trust.md#reconcile-the-running-talos-configuration)
and [Backup](../../runbooks/backup.md#reconcile-the-running-talos-configuration)
smoke suites verified the eight-hour lifetime on newly issued certificates.

The setting applies to every new admin kubeconfig
retrieved from Talos, including those used by kubectl and OpenTofu.
The [Talos generator](https://github.com/siderolabs/talos/blob/v1.14.8/pkg/kubeconfig/generate.go#L76-L95)
sets expiry from the time of issuance and backdates the start for clock
skew. Each cluster's infrastructure suite checks that a fresh certificate has
eight hours remaining within one minute of tolerance.

Existing [Kubernetes client certificates](https://kubernetes.io/docs/concepts/security/hardening-guide/authentication-mechanisms/#x509-client-certificates)
remain valid until their original expiry. The cluster setting controls Kubernetes
certificates independently of local Talos signing. Both checks use the same
eight-hour policy. Single-command helpers release credentials after the
operation and do not renew them during long-running commands.

### Interactive admin sessions

Run `make -C clusters/<cluster> admin-session` directly in a terminal.
The [launcher](../../scripts/admin_session.py) selects Zsh when `$SHELL`
names Zsh and Bash otherwise. To override it, pass `ADMIN_SHELL=bash` or
`ADMIN_SHELL=zsh` to both `tools` and `admin-session`. The latter checks
the shell and pinned clients before requesting a YubiKey touch.

One touch issues an eight-hour Talos `os:admin` client and fetches an
eight-hour Kubernetes admin certificate. The session adds a prefix such
as `[backup,7h59m]` to your normal prompt and recalculates the time until
the earlier expiry at each prompt. At `[backup,expired]`, type `exit` and
start a fresh session. There is no renewal or idle timeout. Use separate
terminals for concurrent sessions.

The child shell starts at the repository root with your usual home,
environment, startup files, aliases and history settings. Commands may
persist in your usual history after logout. Keep secrets out of command
lines. Shell startup files and plugins run with your account's access.

The shell receives the selected client paths before startup and restores
them after reading your configuration. It puts the cluster's `bin/` first
on `PATH` and clears aliases and functions named
`kubectl` or `talosctl` in the child so those names run the pinned clients.
Shorthand aliases such as `k` remain available. Try `kubectl get nodes`,
`talosctl version` or the matching cluster's `kubectl` Make target.

The matching cluster's Make targets reuse the session for kubectl, Talos
upgrades, reboot, ZFS status and OpenTofu provider access. Trust shutdown
and Backup install status, health and storage inventory also reuse it.
Each smoke command uses the Talos client to fetch one disposable kubeconfig.
The infrastructure checks verify the issuance policy. The combined run
shares that kubeconfig with the workload checks. The session files and
their expiry stay unchanged.

Each session uses its own operator-owned `0700` directory on verified
tmpfs. The launcher writes only the two client configurations and
non-secret session metadata there, with file permissions `0600`.
For Zsh the launcher copies its startup hooks to a separate private
`homelab-zsh-*` directory on the same tmpfs. This keeps completion caches
created during system startup out of the checkout. The hooks restore the
operator's startup path for personal settings. The launcher removes the
temporary hooks and any cache there on exit.

Issuance finishes before shell startup. The shell receives paths through
`TALOSCONFIG` and `KUBECONFIG`. It never receives the recovered bootstrap
bundle, CA private key or YubiKey response.

The [shared resolver](../../scripts/homelab/talos/session.py) uses
`HOMELAB_ADMIN_SESSION` as the absolute path to a direct child of the
configured RAM root. It opens `session.json`, `talosconfig` and `kubeconfig`
relative to the verified directory descriptor. Each must be a private,
operator-owned regular file on tmpfs with a single link. The metadata
contains just the cluster name, for example `{"cluster":"backup"}`.

Before returning either client, the resolver checks both contexts against
the requested cluster, Talos node and Kubernetes API endpoint. It verifies
the keys, roles, signatures against the embedded CAs and certificate times.
The earlier expiry ends reuse of both clients. These checks assume the
operator account is trusted. They cannot detect replacement of the entire
workspace by another process running as the same user.

The resolver rejects an empty or invalid marker, an expired session or
a request for a different cluster.
Only an absent marker selects ordinary YubiKey recovery, regardless of
ambient `KUBECONFIG` or `TALOSCONFIG`. On 2026-12-16 the operator verified
that the `kubectl` Make target rejected a mismatched session in both
directions between Trust and Backup without prompting for a touch.

Native `kubectl` and `talosctl` read their own client files directly.
Each API server checks the client certificate presented on a new
connection. The two client certificates can expire at slightly different
times. The prompt shows the earlier expiry and leaves running commands alone.

Full configuration generation, installation, bootstrap, recovery, Trust
`admin-inspect` and Backup disk wipe and pool creation still require the
wrapped identity. OpenTofu state keys, the Trust DNS token, OpenBao
recovery material and KMS secrets each require independent authorization.
ZFS key installation reuses the Kubernetes client and prompts separately
for the enrolled ZFS key. On Backup it also rechecks the live hardware UUID.

The session startup hook defines `exit` so typing it without arguments
at the prompt reports success to Make even after a failed or interrupted
command. Explicit exit codes and subshell exit statuses are preserved.
The launcher removes the workspace on shell exit and handled failures.
To identify a running shell's directory, use `printenv HOMELAB_ADMIN_SESSION`
inside that shell. After a crash or forced termination, check the RAM
workspace paths printed at startup. Confirm the affected session has
stopped and remove only its leftover directory. Other terminals may still
have active sessions. Avoid wildcard cleanup.

Processes under the same account can read session files. Administrators
can export credentials or issue new ones. Cleanup cannot revoke copies
and expiry does not guarantee that established connections close.

## Disk encryption and OpenTofu

- **All ZFS storage:** require encryption, including Piraeus backing storage and manual pools. Native ZFS encryption needs dataset/zvol coverage and inheritance checks; it does not encrypt all pool metadata. Settle the encryption layer and provisioning order for [Piraeus](../../.worklog/todo/1-planned/design-piraeus-storage.md) and [Metal's manual pools](../../.worklog/todo/3-deferred/design-metal-manual-storage.md).
- **Trust ZFS key custody** — After OS unlock, `trust-data` loads its key from the root-only `/var/lib/trust-zfs/keys/data.key` on encrypted `EPHEMERAL`. Keep the same key wrapped in the private repository, recoverable independently of Trust and OpenBao. Verify the wrapped copy before relying on the local file. A [replacement board](../../.worklog/todo/2-nice-to-have/recover-trust-hardware-loss.md) needs its own node KMS registration. [Restore the original ZFS key](../../runbooks/trust-recovery.md#reuse-the-encrypted-trust-data-mirror) before reconnecting the data disks.
- **Backup ZFS key custody:** The separately wrapped `backup-data` key is recoverable with the YubiKey. Deliver the node copy to a root-owned file on encrypted `EPHEMERAL` before commissioning the mirror. After an OS reinstall, restore the original key from the wrapped record before unlocking the pool. [Backup key delivery](../installation/03-backup.md#install-the-backup-zfs-key)
- **OS disks:** All clusters target Talos KMS-backed LUKS2 encryption for sensitive system volumes, including `STATE` and `EPHEMERAL`. Trust uses the independent [coordinator KMS](#trust-bootstrap-kms); Backup, Pi, and Metal use the [OpenBao-backed adapter](#talos-kms-adapter). This does not encrypt every boot partition. Validate volume coverage and compatibility with the assigned OS disks/MD RAID1 on each platform.
- **Manual pools:** preparation and migration must preserve the [manual-storage boundary](../layout.md#provisioning-and-storage-ownership).
- **OpenTofu:** the infrastructure and workload roots on both Trust and Backup enforce AES-GCM for state and plans. Each root recovers its own wrapped 32-byte key through an external provider. Only encrypted state ciphertext may persist in the separate private sibling Git checkout, with one designated operator using local locking. Plaintext state, plans, credentials, provider output and recovery files stay off workstation disk. See the [OpenTofu runbook](../../runbooks/opentofu.md) and [layout](../layout.md#common-cluster-layout).
- **Bootstrap:** Trust's state backend and unlock services must work before its protected storage or OpenBao is available.

## Trust bootstrap KMS

**Decision:** Run a dedicated Python gRPC Talos KMS service on the [Trust/Backup UPS coordinator](../inventory.md#shared-infrastructure), serving Trust only. It must work without OpenBao or a Kubernetes cluster and operate independently of the workstation after [SSH authorization](coordinator-sessions.md). [UPS shutdown management](../../.worklog/todo/1-planned/design-ups-shutdown.md) must work while KMS is locked.

- Wrap a random 32-byte KMS key per Trust node using the [v1 wrapping format](#challenges-derivation-and-wrapped-credentials). The [two-layer KMS design](helper-implementation.md#trust-kms-two-layers) uses that key to protect Talos unlock material in a separate `homelab-kms-v1` envelope retained in LUKS metadata. The [service contract](trust-bootstrap-kms.md#walkthrough-decisions-2026-11-08) records approved payload/session behavior and the test/deployment sequence; the envelope and in-process session core are implemented with public software tests. The coordinator's TLS listener, [node registration and authorization](../../runbooks/main-coordinator.md#enroll-and-authorize-the-trust-pi-kms-key) and encrypted Trust boot are verified.
- Authorize a one-hour KMS boot window from the workstation over SSH using the repository-owned shared SSH key loaded into the workstation agent and the `administrator` account. The YubiKey stays in the laptop; delivery, expiry, and operator controls belong in [coordinator sessions](coordinator-sessions.md).
- Serve gRPC over TLS at the selected `https://kms.k8s-aux.simlun.se`, resolving internally to `10.10.0.5`. Internal DNS and production TLS are deployed; workstation TLS and locked RPC checks passed on 2026-11-11. Use a publicly trusted certificate, renewed through Cloudflare DNS-01 on the coordinator independently of Trust's cert-manager/OpenBao. No private CA or custom Talos build is planned for KMS trust.
- Keep the DNS token and the Certbot snapshot containing the ACME account and TLS private keys in separate authenticated encrypted records under distinct YubiKey-derived contexts. The [public certificate and chain](encrypted-record-storage.md#production-public-certificate) may persist separately on the coordinator. ACME staging and production also have separate contexts, formats and storage paths. The workstation unwraps them after touch and supplies plaintext over SSH under the [session policy](coordinator-sessions.md). The Certbot exception on `ups-aux` permits named secret files on verified non-swappable RAM. The [production renewal workspace policy](coordinator-sessions.md#production-renewal-workspace) permits retention between jobs only during the same TLS authorization. [Deployment of scheduled renewal and reload][coord-work] remains pending. Coordinator-local persistent storage holds ACME/TLS ciphertext and archives, without a required private-repository copy. If that state is lost, explicitly recreate it using the separately retained Cloudflare token. The workstation retrieves, unwraps, and returns state through SSH; new ciphertext is verified there before publication back to the Pi. Production initialization and certificate-reuse recovery passed on 2026-11-11; [production renewal and expiry tests][coord-work] remain open. TLS-only process-lifetime authorization/listener code is implemented with memory-only key handling and instance-bound local delivery; workstation validation passed on 2026-11-11, including restart and reauthorization.
- The coordinator and Trust both depend on public NTP. Working Internet/time service is an accepted cold-start dependency; no RTC is required. Configure Trust's networking, DNS, and NTP before encrypted `STATE` loads, using boot-level settings. The [Trust installer](../../clusters/trust/talos/trust-cp1-zfs.schematic.yaml) supplies these settings. Verify time before TLS-dependent operations.
- **Trusted-network boundary:** TLS authenticates the coordinator to Trust. The stock Talos KMS client does not present client credentials; request UUIDs are identifiers, not authentication. The trusted network is accepted as the client admission boundary. The [host firewall](../network.md#trust-kms-listener-admission) restricts access to the Trust Pi and management networks. Fail closed on locked state, expiry, or unwrap errors.

Startup is **coordinator/time readiness → YubiKey-authorized KMS session → Trust system-volume unlock → ZFS unlock from the protected local key file → workstation/YubiKey OpenBao unseal → transit/KMS readiness → dependent clusters**. Starting hosts remains operator-controlled.

The [draft contract](trust-bootstrap-kms.md#independent-coordinator-loss-recovery-gate)
describes how to rebuild and test the coordinator using [independent recovery material](../backup-and-restore.md#independent-recovery-material).
[Recovery after coordinator loss][recovery-work] still needs verification. The operator
can verify an R2 snapshot while Trust is offline. The [isolated OpenBao
rehearsal](../backup-and-restore.md#openbao-disaster-recovery-rehearsal)
runs on an already unlocked Trust cluster. A cold start still requires
the coordinator's KMS before Trust can run OpenBao.

## Talos KMS adapter

**Decision:** Implement a small Python service using the [Talos KMS protocol](https://github.com/siderolabs/kms-client/blob/main/api/kms/kms.proto), with OpenBao's transit engine performing the cryptography. The protocol is **gRPC**, with `Seal` and `Unseal` RPCs, not a plain HTTP/JSON web API.

- `Seal`: pass the Talos-generated unlock material to transit `encrypt`; return its ciphertext in the protocol's response bytes.
- `Unseal`: pass the stored ciphertext to transit `decrypt`; return the decoded unlock material. Preserve a versioned payload format and the necessary transit key versions.
- Fail closed on backend or decryption errors.

As with [Trust's bootstrap KMS](#trust-bootstrap-kms), we accept the
**trusted network** as the client authorization boundary for Backup
and the planned Pi and Metal adapters.
TLS authenticates the adapter to Talos. The stock Talos client presents
no client credentials. The adapter checks the connection's
[source IP](../network.md#trust-kms-endpoint-readiness) against the
registered address for the UUID supplied by the caller.

The adapter has no operator-controlled boot window. While OpenBao is
available and unsealed, a peer that can connect from a node's registered
address and supply its UUID and sealed disk payload could obtain the
unlock material.

Host the Backup, [Pi][pi-work] and [Metal][metal-work] adapters in Trust Kubernetes. Use one image
and Helm chart with a separate deployment for each cluster. Give each
deployment its own HTTPS endpoint, Trust Kubernetes service account, and
OpenBao Kubernetes auth role scoped to Transit operations on its cluster's
keys. Keep OpenBao tokens in memory and Transit key material in OpenBao.
The [KMS bootstrap helper](../../runbooks/talos-kms-adapter.md#configure-openbao-and-deploy)
uses the wrapped OpenBao bootstrap credential over verified HTTPS. First
enrollment requires explicit confirmation. Routine access setup checks
the key and all required versions before changing the adapter's grants.
For Backup, the `talos-backup` service account in `talos-kms` requests
audience `talos-backup`. Its role issues five-minute batch tokens with
only the matching encrypt and decrypt policy.

[Recovery check enrollment](../../runbooks/talos-kms-adapter.md#preserve-transit-recovery-checks)
uses a separate five-minute batch token with that same policy. Retain
test ciphertexts as [independent wrapped records](../../secrets/yubikey.md#transit-recovery-checks).
During recovery the operator supplies them and the bootstrap token through
standard input to the OpenBao pod while its Services are held.

Trust's independent [bootstrap KMS](#trust-bootstrap-kms) runs on `ups-aux`
and starts before Trust Kubernetes.

Dependent-node unlock requires the Trust-hosted adapter and an available,
unsealed OpenBao. Startup follows **Trust → OpenBao unseal → adapter
readiness → dependent nodes**. The [deployment runbook](../../runbooks/talos-kms-adapter.md)
covers Backup's endpoint, TLS issuance, node admission, and Transit setup.
The [isolated restore](../backup-and-restore.md#openbao-disaster-recovery-rehearsal)
verified Backup Transit v1 decryption. [Live key rotation and recovery across multiple versions][recovery-work]
remain untested.

Networking, DNS, time, and TLS trust must work before encrypted `STATE`
loads. A custom CA stored in `STATE` is unavailable at that point. Verify
these prerequisites during [Backup's first encrypted boot](../installation/03-backup.md#first-encrypted-boot).

## YubiKey configuration runbook

[00 - YubiKey setup](../installation/00-yubikey-setup.md) uses the level1vault live OS and separately imported homelab-hsm checkout. HSM commands install from committed wheels offline; level1vault owns pass storage/retrieval and homelab-hsm owns generation/programming/verification. Initial physical-token and replica-retrieval acceptance is complete; see step 00. Replacement/loss and rotation requirements belong in [recovery procedures](recovery-procedures.md) and [rotation and rollback](rotation-and-rollback.md).

## Remaining decisions

Approved topic decisions and remaining implementation work:

- [Encrypted-record storage](encrypted-record-storage.md) uses the private submodule for durable records and coordinator-local storage for ACME state.
- [YubiKey setup](yubikey-setup.md) — configured and physically verified on all four tokens.
- [Yubico CLI fallback](yubico-fallback.md) — manually verify, debug, and sanity-check our Python implementation with Ubuntu-packaged Yubico tools; reference only, not selected or hardware-tested.
- [Golden-key custody](golden-key-custody.md) — initial generation custody, replication and independent replica retrieval verified.
- [OpenBao unseal](openbao-unseal.md) — workstation initialization and YubiKey-backed unseal verified, including after the [production Raft restore](../../runbooks/trust-recovery.md#clean-reinstall-and-openbao-recovery). A [separate recovery administration credential][recovery-work] remains open.
- [Record maintenance](yubikey.md#record-and-maintenance-requirements) and [bootstrap dependencies](../../secrets/yubikey.md#bootstrap-coverage-still-to-resolve).
- [Coordinator sessions](coordinator-sessions.md) — Trust node authorization and expiry verified. [Live renewal and reload verification][coord-work] remains open.
- [Trust bootstrap KMS contract](trust-bootstrap-kms.md) — encrypted boot verified. [Independent coordinator replacement][recovery-work] still needs a recovery drill.
- [Helper implementation](helper-implementation.md) covers the verified token setup, wrapping helpers and coordinator integrations.
- [Rotation and rollback](rotation-and-rollback.md) — decision approved. [Procedures, verification and deferred rollback protection][recovery-work] are tracked together.
- [Recovery procedures](recovery-procedures.md) — recovery requirements approved. [Commands and drills][recovery-work] are pending.

## Upstream references

- [HKDF (RFC 5869)](https://www.rfc-editor.org/rfc/rfc5869).
- [JSON canonicalization (RFC 8785)](https://www.rfc-editor.org/rfc/rfc8785).
- [Python cryptography HKDF](https://cryptography.io/en/stable/hazmat/primitives/key-derivation-functions/#hkdf) and [AESGCM](https://cryptography.io/en/stable/hazmat/primitives/aead/#cryptography.hazmat.primitives.ciphers.aead.AESGCM).
- [Yubico challenge-response](https://docs.yubico.com/yesdk/users-manual/application-otp/challenge-response.html).
- [YubiKey Manager OTP implementation](https://github.com/Yubico/yubikey-manager/blob/5.9.2/yubikit/yubiotp.py), including legacy firmware support and fixed-length configuration.
- [Talos disk encryption](https://docs.siderolabs.com/talos/v1.14/configure-your-talos-cluster/storage-and-disk-management/disk-encryption).
- [OpenZFS encryption](https://openzfs.github.io/openzfs-docs/man/master/8/zfs-load-key.8.html#encryption).
- [OpenTofu state/plan encryption](https://opentofu.org/docs/language/state/encryption/).
- [Kubernetes Secrets](https://kubernetes.io/docs/concepts/configuration/secret/).
- [OpenBao security model](https://openbao.org/docs/internals/security/).
- [Talos KMS reference implementation](https://github.com/siderolabs/kms-client).
- [Talos v1.14.6 KMS client and TLS behavior](https://github.com/siderolabs/talos/blob/v1.14.6/internal/pkg/encryption/keys/kms.go).
- [Talos preboot networking/DNS/NTP kernel parameters](https://github.com/siderolabs/talos/blob/v1.14.2/website/content/v1.14/reference/kernel.md).
- [OpenBao transit API](https://openbao.org/docs/api/secret/transit/).


## Coordinator host hardening

All three UPS coordinators use the [shared hardening policy](coordinator-hardening.md): restricted SSH/nftables access, automatic security updates without automatic reboots, and memory/service protections. The operator verified hardening on `ups-aux`. The [Pi][pi-work] and [Metal][metal-work] coordinators are planned. KMS-specific service and network restrictions remain part of its setup.

## Coordinator local account passwords

Each coordinator has an independently random `administrator` password, wrapped
with the existing YubiKey foundation and owned by this repository. See the
[manifest](../../secrets/manifest.json) for identifiers and the
[runbook](../../runbooks/coordinator-passwords.md) for creation and delivery.
SSH remains key-only with the repository-owned shared key and passwordless sudo.
Only explicit recovery reveal displays plaintext. All three wrapped
passwords are committed privately. Delivery and console login passed on
`ups-aux`. The [Pi][pi-work] and [Metal][metal-work] coordinators still need verification.

## Coordinator SSH identity

The three coordinators share one randomly generated, passphrase-less Ed25519
private key, persisted only as a YubiKey-wrapped record in the private `homelab-secrets` submodule and
recovery clones. Its public key is committed normally. Unwrap directly into the
local workstation OpenSSH agent for a one-hour lifetime before management
operations; never write a plaintext private-key file or forward the agent.
Agent memory remains within the workstation secret-handling boundary.
The [SSH key runbook](../../runbooks/coordinator-ssh-key.md) covers setup,
migration, loading and removal. The operator verified SSH access on `ups-aux`.

[coord-work]: ../../.worklog/doing/automate-trust-coordinator-certificate-renewal.md
[recovery-work]: ../../.worklog/todo/1-planned/prepare-independent-recovery.md
[pi-work]: ../../.worklog/todo/1-planned/prepare-pi-bootstrap.md
[metal-work]: ../../.worklog/todo/3-deferred/prepare-metal-bootstrap.md
