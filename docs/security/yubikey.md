# YubiKey security

See [credential use and recovery](../../secrets/yubikey.md) for what must
be available before Trust and OpenBao start. Use the
[public inventory](../../secrets/README.md) to look up individual records.

## Model

The [four YubiKeys](../inventory.md#security-keys) hold the same 20-byte
golden key in OTP slot 2. Each requires touch for HMAC-SHA1 challenge-response.
Slot 1 stays untouched. All four passed [setup and verification](../installation/00-yubikey-setup.md)
on 2026-11-04.

A public identifier selects a credential. The workstation turns that
identifier into a challenge. All four tokens produce the same response
for the same challenge, so any one of them can supply the input for
deriving the wrapping key. Recovery also requires the matching
[encrypted record](encrypted-record-storage.md). The credential itself
lives outside the token.

## Identifier and challenge format

```text
homelab/v1/<scope>/<purpose>/<resource>/r<generation>
```

| Field | Meaning |
| --- | --- |
| `v1` | Lookup-protocol version. |
| `scope` | Cluster, supporting host, or recovery scope. |
| `purpose` | Distinct use, such as `zfs`, `openbao-unseal`, or `dns-api`. |
| `resource` | Stable resource identifier that may contain multiple path segments. |
| `r<generation>` | Wrapping-key generation, starting at `r1`. |

Use lowercase ASCII letters, digits, hyphens and `/` with nonempty path
segments. Preserve the exact bytes when moving records or renaming hosts.
Do not normalize case, include whitespace or append a newline.

Construct the v1 challenge from the identifier's ASCII bytes.

```text
challenge = ASCII(Base64(SHA256(ASCII(identifier))))
```

Use padded standard Base64. The challenge is exactly 44 ASCII bytes with
no newline or NUL, within the [64-byte limit](https://developers.yubico.com/Developer_Program/Guides/Touch_triggered_OTP.html).
Enable variable-length processing (`HMAC_LT64`, `lt64(True)`) on every
token. Without it, [firmware 2.2](https://github.com/Yubico/yubico-pam/blob/master/ykpamcfg.c)
can return identical responses for different challenges. Follow the
[approved setup](yubikey-setup.md) and verify each device against software
HMAC before acceptance. The setup helper uses an in-memory test credential
to verify that the tokens are interchangeable.

The [v1 wrapping specification](security.md#challenges-derivation-and-wrapped-credentials)
defines how the raw response feeds HKDF-SHA-256 and AES-256-GCM, which
metadata is authenticated and how to validate revisions.

## Record and maintenance requirements

- Use one wrapped record per independently managed credential, including
  one per ZFS encryption root. Finalize identifiers only once the resource
  boundaries are known. Leave undecided scopes and mappings marked TBD.
- Register durable wrapped records in the [manifest](../../secrets/manifest.json)
  with the exact identifier, root generation and relative filename. Keep
  wrapping parameters and revisions in the authenticated record. Follow the
  [storage policy](encrypted-record-storage.md) for coordinator-local state.
- Document consumers, recovery dependencies and verification in the owning
  runbooks. Distinguish plans, configured credentials and verified recovery.
  Keep bootstrap material accessible independently of the service it recovers.
- Keep required older generations and payloads until migration and restore
  tests pass. Follow [rotation and rollback](rotation-and-rollback.md) and
  keep the standalone [Emergency Recovery Guide](../emergency-recovery-guide.md)
  synchronized with the public protocol.
- Record only public metadata. Never document golden-key bytes, HMAC
  responses, derived keys or plaintext credentials.
