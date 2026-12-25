# Emergency Recovery Guide

**Non-secret, single-file draft.** For recovering Trust and OpenBao when the original hardware or services are unavailable.

[Complete and test the commands and recovery metadata][recovery-work] before use. Essential instructions are included here so the guide can be used without other local documents.

## Revision and recovery metadata

All entries must be non-secret. The [independent recovery worklog][recovery-work] tracks the missing fields below.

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
| Trust coordinator KMS | `https://kms.k8s-aux.simlun.se` (`10.10.0.5:443`). See [coordinator startup](#trust-coordinator-startup). [Independent rebuild testing][recovery-work] remains open. |
| KMS adapter endpoint, TLS trust, early-boot networking, transit key mapping/versions | TBD. Include the Trust workload image and chart references and each deployment's Trust service account and OpenBao role. |
| Transit verification records | For every `recovery.requiredVersions` entry in `secrets/openbao/transit/talos-*.yaml`, retain `secrets/wrapped/trust-openbao-transit-check-<name>-v<version>-r1.json` independently. Backup needs `talos-backup` v1. Never create these records during recovery. |
| Manual startup with intact disks and state | [Start the homelab](../runbooks/startup.md). [Full cold-start rehearsal and per-device power-return behavior](../.worklog/todo/1-planned/design-ups-shutdown.md) remain unverified. |

## Required access and operating rules

Use one working YubiKey, the required wrapped records, and a recovery workstation with the specified tools. All homelab secrets are rooted in the 20-byte golden key through derivation, wrapping, or OpenBao protected by wrapped unseal material. All four tokens share the golden key and HMAC-SHA1 settings and are kept at separate locations; identical effective challenges produce identical responses. One token suffices; if none works, obtain the separately held offline golden key.

- Wrapped `homelab-wrap-v1` records may be stored in Git, on workstation disk, and on consuming hosts. Never write decrypted secrets, golden-key material, HMAC responses, derived keys, or OpenBao snapshots to workstation disk, including temporary files, caches, shell history, logs, state, or saved plans. Verify memory-only handling, including approved swap protection, hibernation, subprocesses, and failure paths. OS paging is permitted only with verified RAM-only zram without writeback or active plain dm-crypt swap matching root-owned crypttab configuration using a fresh random key source. Unprotected/unverified swap is rejected; containers and VMs must account for host paging too. This exception permits no explicit plaintext files and no hibernation.
- Hardware challenge-response requires touch; the golden-key software fallback cannot enforce it.
- Preserve manual non-Piraeus ZFS pools during installation or repair.
  Never wipe or initialize them. On a replacement Trust Pi, recover the
  original ZFS key from its [wrapped copy](security/security.md#disk-encryption-and-opentofu)
  and install it on encrypted `EPHEMERAL` before reconnecting the data
  disks. Verify automatic import and unlock. For read-only access, see
  [Trust data recovery on the workstation](../runbooks/trust-recovery.md#recover-trust-data-on-the-workstation).
- Trust needs independent DNS, Internet and public NTP for cold start.
  Recover the coordinator without relying on OpenBao or another cluster.
  TLS authenticates the server. Keep the network trusted because a client
  UUID alone cannot authenticate a node.
- After UPS-triggered shutdown, power machines on manually, one at a time, with Trust services ready before dependent clusters. Disable automatic power-return startup and wake sources where supported; account for device limitations.

## Recovery repository and local records

Use the checked-out repositories and their Git history to find `secrets/wrapped/` and the public identifier-to-file manifest at `secrets/manifest.json`, this guide, and helper source without GitHub or OpenBao. Shared wrap/unwrap source and dependency pins live at `tools/homelab-hsm/homelab_secrets/`; homelab-hsm also owns generation and token programming/verification, while application-specific delivery remains in the parent. The restic repository lives in R2 and [will be copied to a separate drive](../.worklog/todo/1-planned/verify-openbao-scheduled-backups.md) kept offline between copy runs. Keep the repository password independently recoverable. Required binaries and dependencies still need an [acquisition procedure][recovery-work].

### Trust coordinator startup

Keep the original `secrets/wrapped/trust-cp1-kms-r1.json` and any older
generations required by disks. This private record protects the key needed
to open Talos's `homelab-kms-v1` envelopes in LUKS metadata. **Never
re-enroll to recover encrypted disks.** Also preserve the wrapped SSH key,
`ups-aux-cloudflare-dns-api.json` and the Talos bootstrap identity.

Only the coordinator SD card holds the wrapped Certbot state and archives.
If lost, rebuild and harden `ups-aux`, independently verify the replacement
SSH host key, install the service and [recreate the ACME/TLS identity](../runbooks/trust-kms-cloudflare.md#replace-a-lost-production-identity)
using the preserved DNS token. This requires working DNS and ACME issuance.
It leaves the Trust key unchanged. [Full coordinator replacement][recovery-work] remains unverified.

For an intact coordinator, use the trusted workstation checkout, local SSH
agent and YubiKey. Use the helpers over host-verified SSH as `administrator`.
Keep secrets out of arguments, persistent files and logs. Never send the
golden key or raw HMAC responses.

1. Load a missing agent key with `make -C support/ups ssh-key-load`.
   Run `make -C support/ups -j1 verify-hardening kms-tls-status HOST=ups-aux`.
   Resolve any active boot before proceeding.
2. With KMS locked and TLS disabled after a restart, run
   `make -C support/ups kms-tls-authorize HOST=ups-aux`.
   Touch as prompted. Only the TLS key and chain stay in listener memory
   after the transient Certbot job exits. Use matching workstation and
   coordinator helpers. The updated helpers recover the saved public
   certificate alongside the wrapped identity. This command leaves the
   renewal timer off. To restore [automatic checks](../runbooks/trust-kms-cloudflare.md#automatic-renewal-on-ups-aux)
   on a prepared coordinator, use `kms-tls-authorize-renewal` instead
   when authorizing TLS.
3. With TLS active, run `make -C support/ups kms-tls-check HOST=ups-aux`.
   Require trusted TLS and locked Seal and Unseal responses.
4. Immediately before manually booting Trust, run
   `make -C clusters/trust kms-window-open`. The one-hour deadline
   starts on activation and requests cannot extend it. After both system
   volumes unlock, run `make -C clusters/trust -j1 kms-window-lock kms-window-status`.
   Require zero time remaining and no authorized nodes. A coordinator
   restart clears both TLS and node authorization.

## Recover core-secret access

1. Select the recorded HMAC slot and protocol version. Obtain the specified helper and verify its integrity.
2. Load the exact public challenge and derivation/wrapping parameters.
3. Query the token and touch it; keep responses and subsequent secret values in memory.
4. Derive or unwrap R2 access, backup-decryption, OpenBao unseal/recovery, and node bootstrap/unlock material using the independent payloads. HMAC alone cannot recreate externally issued credentials or OpenBao-generated material.

If a token fails, obtain another token and the guide. Never guess encoding; overwriting occupied slot 2 requires a separate explicit replacement confirmation.

## V1 wrapping protocol

**Token/wrapping foundation physically verified; [service recovery drills][recovery-work] pending.** This embedded specification must remain synchronized with the maintained security policy.

Records have exactly seven fields: `format` (`homelab-wrap-v1`), `root_key` (public generation label, initially `golden-1`), `key_id`, `revision`, `salt`, `nonce`, and `ciphertext`. Root labels use lowercase ASCII letters, digits, and hyphens. Identifiers follow `homelab/v1/<scope>/<purpose>/<resource>/r<generation>`, with lowercase ASCII letters, digits, hyphens, and slash-separated nonempty segments; no whitespace or trailing newline. [Exact resource identifiers][recovery-work] remain to be recorded.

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

Obtain the expected identifier and allowed root generation independently; compare them before querying the token. Reject unknown formats, missing/extra/duplicate fields, invalid types/encodings/lengths, and failed authentication. Release plaintext only after authentication succeeds. [Confirm helper size limits][recovery-work] before distributing this guide. Initial tooling does not independently enforce record freshness.

Every encryption uses fresh cryptographic random salt and nonce; never reuse a key/nonce pair. Updates/rewrapping increment the record revision. An old authentic record can still decrypt. Track revisions and explicitly select records for recovery; [strong rollback enforcement][recovery-work] through independently trusted revision or digest state is deferred. Retain the generations and records needed by the selected disk or snapshot. Changing the identifier's wrapping generation cannot revoke a token sharing the golden key.

The helper uses Python `cryptography` HKDF/AESGCM and an RFC 8785-compatible serializer; pins live in `tools/homelab-hsm/homelab_secrets/pyproject.toml`. Prepare the workstation while online with `make python-tools`. Only the HSM project ships offline wheels. Verify the prepared environment offline with `make python-check`. Token replacement uses the standalone HSM CLI inside level1vault, with encrypted pass custody as documented in step 00. [Independent recovery environment verification][recovery-work] remains open. KMS session expiry discards the node KMS keys, derived payload keys, and secret copies, separately from the coordinator's longer-lived DNS/TLS/ACME material. Raw YubiKey responses and wrapping keys remain only briefly on the workstation.

## Golden-key fallback and replacement token

Retrieve the required golden-key generation from the air-gapped, replicated Level 1 Password Management system. Each entry holds the key as exactly 40 hexadecimal characters, preserving leading zeros, and its generation label matching the record's `root_key`. Level 1's internal procedures and locations are outside this guide. Load the key into the verified memory-only session without logging. The helper must compute HMAC-SHA1 over identical effective challenge bytes, then apply the same derivation/unwrap steps.

Replacement programming must use the same key/settings with **touch required**, preserve occupied slots unless explicitly approved, verify behavior, record the non-secret device identity, and return the token to its separate location. See [step 00](installation/00-yubikey-setup.md) for programming and verification and the [offline runbook](../runbooks/yubikey-setup.md#verify-or-replace-an-occupied-slot) for slot replacement. Initial offline tool installation, physical-token checks and independent replica retrieval passed on 2026-11-04. [Recovery-tool refreshes and full service-recovery drills][recovery-work] remain separate.

## Restore Trust and OpenBao

Use the [Trust Pi rebuild checklist](../runbooks/trust-recovery.md#trust-pi-rebuild-checklist) when the repository is available. It distinguishes booting intact OS disks, replacing one mirror member, and reinstalling Talos.

For Trust infrastructure, restore the encrypted
`trust-infrastructure.tfstate` in the private sibling checkout
`homelab-opentofu-state` and the wrapped state key
`secrets/wrapped/trust-opentofu-state-r1.json`. Recover both independently
of Trust, OpenBao, and `ups-aux`. Review the state against the live cluster
using the [Trust infrastructure checks](../runbooks/opentofu.md#trust-infrastructure)
before applying. On a rebuilt cluster, recover
`secrets/wrapped/trust-cert-manager-cloudflare.json` independently.
Once the `cert-manager` namespace exists, run
`make -C clusters/trust cert-manager-dns-token` from the repository root
in a Trust admin shell and [verify DNS-01 issuance](../runbooks/trust-cert-manager.md#verify-staging-dns-01)
before restoring OpenBao.

For the Trust workload root, restore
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
[scheduled Job](../runbooks/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
imports into the isolated release and leaves it sealed.

1. Capture the `RESTORE PASSED` line before the Job pod disappears. Match
   the ID, digest and creation time with the source receipt.
2. Before inspection, pause only the `openbao-restore` CronJob and wait for
   active restores to finish. Use `make -C clusters/trust openbao-restore-unseal`
   with the original wrapped share. Verify administrative access and
   fixture readback through Kubernetes exec and the isolated pod's
   loopback TLS listener. Keep credentials and returned values in memory.
3. [Reseal the rehearsal instance](../runbooks/trust-openbao-backup-operations.md#reseal-and-resume-the-restore-schedule)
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

Record results in the [independent recovery worklog][recovery-work]. Rehearse [complete Trust hardware loss](../.worklog/todo/2-nice-to-have/recover-trust-hardware-loss.md) separately.

Test token failure and the Level 1 fallback, coordinator rebuild with independent SSH access, and the OpenBao restore on Trust. Record the repository commit, snapshot identity, key generations, tool versions, result, and recovery time without secrets.

Fill every recovery-critical field and embed exact acquisition, operating, and failure-handling commands in this file. Test touch enforcement and matching responses across all tokens and the software fallback without recording secret output. Verify the OpenBao restore from R2 on the disposable Trust instance, keeping credentials and snapshots off workstation disk.

## Maintenance references

These references do not replace embedded emergency instructions.

- Policies: `docs/security/security.md` and `docs/backup-and-restore.md`.
- Keep the embedded protocol synchronized with [v1 challenges](security/yubikey.md#identifier-and-challenge-format) and the [wrapping specification](security/security.md#challenges-derivation-and-wrapped-credentials). Before distributing this guide, verify the recovery-critical identifiers against the [manifest](../secrets/manifest.json) and include them in the standalone instructions.
- See `docs/installation/README.md` for first installation and `runbooks/README.md` for operation and recovery. Step 00 completed physical programming, cross-token/software checks and independent replica retrieval on 2026-11-04.
- [Production OpenBao restore](../runbooks/trust-openbao-restore.md), [unseal](../runbooks/trust-openbao-initialize.md#unseal-and-verify), [dependent cluster KMS](../runbooks/talos-kms-adapter.md) and [Trust bootstrap KMS](../runbooks/main-coordinator.md).
- [OpenBao Raft snapshot API](https://openbao.org/docs/api/system/storage/raft/).
- [YubiKey Manager OTP commands](https://docs.yubico.com/software/yubikey/tools/ykman/OTP_Commands.html) and [OTP implementation](https://github.com/Yubico/yubikey-manager/blob/5.9.2/yubikit/yubiotp.py).

[recovery-work]: ../.worklog/todo/1-planned/prepare-independent-recovery.md
