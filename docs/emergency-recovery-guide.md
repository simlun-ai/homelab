# Emergency Recovery Guide

**Non-secret, single-file draft.** For recovering Trust and OpenBao when the original hardware or services are unavailable.

Exact commands and recovery metadata must be completed and tested before use. Essential instructions are included here so the guide can be used without other local documents.

## Revision and recovery metadata

All entries must be non-secret.

| Field | Value |
| --- | --- |
| Guide revision / repository commit; last verified restore | TBD. |
| Core-secret protocol version and YubiKey HMAC slot | `homelab-wrap-v1`; OTP slot 2 selected, 44-byte Base64 challenges with HMAC_LT64, touch required. All four tokens programmed and verified 2026-11-04; see step 00. |
| Effective challenge bytes, encoding, purpose identifiers, length/padding | V1 construction below; all four devices verified; exact production recovery identifiers TBD. |
| Derivation/wrapping algorithms, output encoding, public parameters | HKDF-SHA-256 + AES-256-GCM; JSON/JCS and padded Base64 as specified below. |
| Snapshot OpenBao version, ARM64 Pi and workstation recovery images/tools; independent acquisition locations | TBD. |
| OpenBao rehearsal on a working Trust cluster | `openbao-restore/openbao-restore-0`, 10 GiB `trust-zfs-rehearsal` claim, loopback TLS. The restore Job has a 512 MiB main container limit and 256 MiB memory-backed workspace. The server has a 256 MiB memory-backed `/tmp`. |
| Tool and backup integrity/checksum verification | TBD. |
| R2 locator and snapshot selection | Recover `secrets/wrapped/trust-openbao-r2-repository-r1.json` from the pinned private submodule or its offline copy. It contains the complete restic locator. The restore helper selects the latest completed Trust snapshot by default and verifies its receipt and digest. |
| Additional backup-encryption details | TBD. |
| Independent encrypted-payload references | Wrapped records in the private `secrets/wrapped/` submodule, with public manifest `secrets/manifest.json` in the parent clone. OpenBao Shamir seal: one share, threshold one; identifier `homelab/v1/trust/openbao-unseal/share-1/r1`. Wrapped share file `trust-openbao-unseal-share-1-r1.json`. Bootstrap root token file `trust-openbao-initial-root-token-r1.json` is held separately. Recovery administration credential TBD. Accessible without Trust, GitHub, or existing R2 credentials. |
| Golden-key retrieval procedure reference | Level 1 Password Management system; exact retrieval steps outside this repository. Never record the key here. |
| Auxiliary network and static hosts | `k8s-aux` (VLAN 10), `10.10.0.0/24`, gateway `10.10.0.1`. `ups-aux` is `10.10.0.5`, the Trust Talos node is `10.10.0.10`, and the Backup Talos node is `10.10.0.15`. |
| Trust coordinator KMS endpoint, public TLS/DNS-01, preboot DNS/NTP, session controls | TBD; include service acquisition, independent wrapped-payload references, and coordinator rebuild instructions. |
| KMS adapter endpoint, TLS trust, early-boot networking, transit key mapping/versions | TBD. Include the Trust workload image and chart references and each deployment's Trust service account and OpenBao role. |
| Transit verification records | For every `recovery.requiredVersions` entry in `secrets/openbao/transit/talos-*.yaml`, retain `secrets/wrapped/trust-openbao-transit-check-<name>-v<version>-r1.json` independently. Backup needs `talos-backup` v1. Never create these records during recovery. |
| Per-device power-return limitations and manual startup procedure | TBD. |

## Required access and operating rules

Use one working YubiKey, the required wrapped records, and a recovery workstation with the specified tools. All homelab secrets are rooted in the 20-byte golden key through derivation, wrapping, or OpenBao protected by wrapped unseal material. All four tokens share the golden key and HMAC-SHA1 settings and are kept at separate locations; identical effective challenges produce identical responses. One token suffices; if none works, obtain the separately held offline golden key.

- Wrapped `homelab-wrap-v1` records may be stored in Git, on workstation disk, and on consuming hosts. Never write decrypted secrets, golden-key material, HMAC responses, derived keys, or OpenBao snapshots to workstation disk, including temporary files, caches, shell history, logs, state, or saved plans. Verify memory-only handling, including approved swap protection, hibernation, subprocesses, and failure paths. OS paging is permitted only with verified RAM-only zram without writeback or active plain dm-crypt swap matching root-owned crypttab configuration using a fresh random key source. Unprotected/unverified swap is rejected; containers and VMs must account for host paging too. This exception permits no explicit plaintext files and no hibernation.
- Hardware challenge-response requires touch; the golden-key software fallback cannot enforce it.
- Preserve manual non-Piraeus ZFS pools during node installation or repair; do not wipe or initialize them. For a replacement Trust Pi, recover the original ZFS key from its independently stored YubiKey-wrapped record, import and unlock the existing data disks, and restore the local key file on the encrypted Talos system volume. See the [ZFS key custody decision](security/security.md). For the verified workstation import and memory-only key-loading example, see [Trust data recovery on the workstation](installation/02-trust.md#recover-trust-data-on-the-workstation).
- Trust recovery must work without its failed OpenBao instance or another cluster. Its system-volume KMS runs independently on the Trust/Backup coordinator; public NTP/Internet is an accepted cold-start dependency. DNS, TLS, and ACME payloads are encrypted at rest. Keep the YubiKey in the workstation laptop and unwrap the repository-owned coordinator SSH key into the local workstation agent (see `runbooks/coordinator-ssh-key.md`) and use the `administrator` account with verified coordinator host identity to deliver authorized material through SSH standard input and a restricted local Unix socket. Send plaintext runtime credentials and unwrapped random 32-byte KMS keys for explicitly authorized Trust nodes, never the golden key or raw HMAC responses; keep secrets out of arguments, files, and logs. KMS authority lasts one hour from successful activation, measured by the coordinator's monotonic clock; requests do not extend it. Expiry or explicit lock discards KMS authority. DNS/TLS/ACME secrets last for the coordinator process lifetime. SSH may disconnect; coordinator restart requires fresh authorization. SSH access must work without Trust/OpenBao. The node KMS key is itself YubiKey-wrapped in a `homelab-wrap-v1` record stored in the private records repository and coordinator storage. It protects Talos unlock secrets in a distinct `homelab-kms-v1` envelope stored in disk LUKS metadata. Seal creates that envelope during disk preparation; Unseal decrypts it on later boots. Recover the existing node KMS key rather than generating a replacement; retain older generations required by disks. Exact delivery commands and the inner envelope specification remain pending. Communication uses TLS on a trusted network; additional host-to-host network hardening remains TBD.
- Coordinator ACME/TLS ciphertext and archives live only on the coordinator SD card. After an ordinary reboot, retrieve the wrapped state over verified SSH, unwrap it in workstation memory with the YubiKey, and stream it back to protected coordinator RAM. If the card/state is lost, explicitly recreate the ACME/TLS identity using the independently preserved Cloudflare DNS credential from the private records repository; working DNS and ACME issuance are required. This does not recreate node KMS keys or Talos authority. Coordinator-local staging lifecycle and production initialization/certificate-reuse recovery are verified; actual production renewal/expiry remains pending. TLS-only listener authorization is implemented but not deployment-verified: process restart clears TLS, and fresh workstation/YubiKey recovery is required before the listener can reopen. KMS remains locked in this slice.

- After UPS-triggered shutdown, power machines on manually, one at a time, with Trust services ready before dependent clusters. Disable automatic power-return startup and wake sources where supported; account for device limitations.

## Recovery repository and local records

Use the checked-out repositories and their Git history to find `secrets/wrapped/` and the public identifier-to-file manifest at `secrets/manifest.json`, this guide, and helper source without GitHub or OpenBao. Shared wrap/unwrap source and dependency pins live at `tools/homelab-hsm/homelab_secrets/`; homelab-hsm also owns generation and token programming/verification, while application-specific delivery remains in the parent. The restic repository lives in R2 and will be copied to a separate drive kept offline between copy runs. Keep the repository password independently recoverable. Required binaries and dependencies still need an acquisition procedure.

The coordinator uses its own locally deployed wrapped records at startup; planned Ansible provisioning copies ciphertext without decrypting it. Implementation remains pending.

## Recover core-secret access

1. Select the recorded HMAC slot and protocol version. Obtain the specified helper and verify its integrity.
2. Load the exact public challenge and derivation/wrapping parameters.
3. Query the token and touch it; keep responses and subsequent secret values in memory.
4. Derive or unwrap R2 access, backup-decryption, OpenBao unseal/recovery, and node bootstrap/unlock material using the independent payloads. HMAC alone cannot recreate externally issued credentials or OpenBao-generated material.

If a token fails, obtain another token and the guide. Never guess encoding; overwriting occupied slot 2 requires a separate explicit replacement confirmation.

## V1 wrapping protocol

**Token/wrapping foundation physically verified; service-recovery integration pending.** This embedded specification must remain synchronized with the maintained security policy.

Records have exactly seven fields: `format` (`homelab-wrap-v1`), `root_key` (public generation label, initially `golden-1`), `key_id`, `revision`, `salt`, `nonce`, and `ciphertext`. Root labels use lowercase ASCII letters, digits, and hyphens. Identifiers follow `homelab/v1/<scope>/<purpose>/<resource>/r<generation>`, with lowercase ASCII letters, digits, hyphens, and slash-separated nonempty segments; no whitespace or trailing newline. Exact resource identifiers remain to be recorded.

`revision` is an integer from 1 through 9007199254740991. Salt, nonce, and ciphertext use canonical padded standard Base64 without whitespace. Decode a 32-byte salt, a 12-byte nonce, and ciphertext ending in the full 16-byte GCM tag.

```text
challenge = ASCII(Base64(SHA256(ASCII(key_id))))
response = HMAC-SHA1(golden_key, challenge)
info = ASCII("homelab-wrap-v1") || NUL || ASCII(root_key) || NUL || ASCII(key_id)
wrapping_key = HKDF-SHA-256(input=response, salt=salt, info=info, length=32)
header = record without ciphertext
aad = UTF8(JCS(header))
secret_bytes = AES-256-GCM.decrypt(wrapping_key, nonce, ciphertext, aad)
```

The token computes the HMAC with touch; software fallback performs the identical operation. The challenge is exactly 44 bytes: padded standard Base64 of the full SHA-256 digest, with no whitespace or newline. Enable `HMAC_LT64` on every token; the SDK pads the USB frame and the token processes only the 44 challenge bytes. Use the raw 20-byte response, full HKDF extract-and-expand, one zero byte for each `NUL`, byte concatenation for `||`, and RFC 8785 canonicalization for `JCS`.

Obtain the expected identifier and allowed root generation independently; compare them before querying the token. Reject unknown formats, missing/extra/duplicate fields, invalid types/encodings/lengths, and failed authentication. Release plaintext only after authentication succeeds. Helper size limits remain TBD. Strong rollback enforcement is deferred; initial tooling does not independently enforce record freshness.

Every encryption uses fresh cryptographic random salt and nonce; never reuse a key/nonce pair. Updates/rewrapping increment the record revision. An old authentic record can still decrypt. Track revisions and explicitly select records for recovery; strong rollback enforcement through independently trusted revision or digest state is deferred. Retain the generations and records needed by the selected disk or snapshot. Changing the identifier's wrapping generation cannot revoke a token sharing the golden key.

The helper uses Python `cryptography` HKDF/AESGCM and an RFC 8785-compatible serializer; pins live in `tools/homelab-hsm/homelab_secrets/pyproject.toml`. Prepare the workstation while online with `make python-tools`. Only the HSM project ships offline wheels. Verify the prepared environment offline with `make python-check`. Token replacement uses the standalone HSM CLI inside level1vault, with encrypted pass custody as documented in step 00. Preparing and verifying the complete recovery environment independently remains TBD. KMS session expiry discards the node KMS keys, derived payload keys, and secret copies, separately from the coordinator's longer-lived DNS/TLS/ACME material. Raw YubiKey responses and wrapping keys remain only briefly on the workstation.

## Golden-key fallback and replacement token

Retrieve the required golden-key generation from the air-gapped, replicated Level 1 Password Management system. Each entry holds the key as exactly 40 hexadecimal characters, preserving leading zeros, and its generation label matching the record's `root_key`. Level 1's internal procedures and locations are outside this guide. Load the key into the verified memory-only session without logging. The helper must compute HMAC-SHA1 over identical effective challenge bytes, then apply the same derivation/unwrap steps.

Replacement programming must use the same key/settings with **touch required**, preserve occupied slots unless explicitly approved, verify behavior, record the non-secret device identity, and return the token to its separate location. Initial programming, verification, and slot-replacement commands are documented in [step 00](installation/00-yubikey-setup.md); initial offline tool installation, physical-token checks and independent replica retrieval passed on 2026-11-04. Future recovery-tool refreshes and full service-recovery drills remain separate.

## Restore Trust and OpenBao

Use the [Trust Pi rebuild checklist](installation/02-trust.md#trust-pi-rebuild-checklist) when the repository is available. It distinguishes booting intact OS disks, replacing one mirror member, and reinstalling Talos.

For the Trust OpenTofu infrastructure pilot, restore the encrypted
`trust-infrastructure.tfstate` in the private sibling checkout
`homelab-opentofu-state` and the wrapped state key
`secrets/wrapped/trust-opentofu-state-r1.json`. Recover both independently
of Trust, OpenBao, and `ups-aux`. Review the state against the live cluster
using the [Trust OpenTofu bootstrap runbook](../runbooks/trust-opentofu-bootstrap.md)
before applying. For the OpenBao workload root, restore
`trust-workload.tfstate` from the same private checkout and recover
`secrets/wrapped/trust-opentofu-workload-state-r1.json`. Review with
`make -C clusters/trust tofu-workload-plan` on the designated workstation.
Preserve the existing `trust-data` pool and its separate wrapped key.

Trust takes online Raft snapshots and sends them to Cloudflare R2 using
restic. Keep the wrapped R2 locator, reader credential and restic password
available independently. On the workstation, run
`make -C clusters/trust openbao-restore-plan` to verify a completed
snapshot in memory, even with Trust offline. Record the ID, SHA-256,
creation time and OpenBao version. Choose a snapshot that covers all
required Transit keys and versions.

### Inspect the scheduled rehearsal

This path needs a running Trust cluster. Production stays online. The
[scheduled Job](installation/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
imports into the isolated release and leaves it sealed.

1. Capture the `RESTORE PASSED` line before the Job pod disappears. Match
   the ID, digest and creation time with the source receipt.
2. Before inspection, pause only the `openbao-restore` CronJob and wait for
   active restores to finish. Use `make -C clusters/trust openbao-restore-unseal`
   with the original wrapped share. Verify administrative access and
   fixture readback through Kubernetes exec and the isolated pod's
   loopback TLS listener. Keep credentials and returned values in memory.
3. [Reseal the rehearsal instance](installation/trust-openbao-backup-operations.md#reseal-and-resume-the-restore-schedule)
   and verify it is initialized and sealed before resuming the schedule.
   Confirm production is healthy. Keep the release and its claim in place.
   The next restore replaces the claim.

### Restore production after a Trust rebuild

Follow the [production restore runbook](../runbooks/trust-openbao-restore.md)
using the OpenBao version recorded for the snapshot.

1. Hold traffic and jobs. The restore helper initializes a fresh Raft claim
   with temporary credentials in memory, force-imports the verified snapshot
   and checks that OpenBao is sealed.
2. Run `make -C clusters/trust openbao-unseal` with the original wrapped
   share and a YubiKey. Run `make -C clusters/trust openbao-restore-verify`
   against the **production** pod to check the original token, Zot secret
   and decryption of every saved Transit test ciphertext. Keep Services
   and jobs on hold if any check fails.
3. After successful verification, restore Services and jobs. Restore the KMS
   adapters in Trust and verify each deployment's OpenBao login, endpoint,
   early-boot network access and TLS trust before starting dependent nodes.
   Trust unlocks through its independent coordinator KMS.
4. Start dependent clusters manually, one machine at a time, checking KMS
   unlock, dependencies and storage.

## Complete before relying on this guide

Test token failure and the Level 1 fallback, coordinator rebuild with independent SSH access, and the OpenBao restore on Trust. Record the repository commit, snapshot identity, key generations, tool versions, result, and recovery time without secrets.

Fill every recovery-critical field and embed exact acquisition, operating, and failure-handling commands in this file. Test touch enforcement and matching responses across all tokens and the software fallback without recording secret output. Verify the OpenBao restore from R2 on the disposable Trust instance, keeping credentials and snapshots off workstation disk.

## Maintenance references

These references do not replace embedded emergency instructions.

- Policies: `docs/security/security.md` and `docs/backup-and-restore.md`.
- Credential catalogue and v1 challenge format: `docs/security/yubikey.md`; wrapping specification: `docs/security/security.md`. Keep the embedded protocol synchronized and add exact recovery-critical identifiers before distributing the guide.
- Installation plan and runbooks: `docs/installation/README.md`, `docs/installation/00-yubikey-setup.md`, `docs/installation/01-main-coordinator.md`, `docs/installation/02-trust.md`. Step 00 completed physical programming, cross-token/software checks and independent replica retrieval on 2026-11-04.
- [Production OpenBao restore](../runbooks/trust-openbao-restore.md). Planned operating runbooks: `runbooks/unseal-openbao.md`, `runbooks/operate-talos-kms.md`, `runbooks/operate-trust-bootstrap-kms.md`.
- [OpenBao Raft snapshot API](https://openbao.org/docs/api/system/storage/raft/).
- [YubiKey Manager OTP commands](https://docs.yubico.com/software/yubikey/tools/ykman/OTP_Commands.html) and [OTP implementation](https://github.com/Yubico/yubikey-manager/blob/5.9.2/yubikit/yubiotp.py).
