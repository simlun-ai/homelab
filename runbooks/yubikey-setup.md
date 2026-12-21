# Troubleshoot offline YubiKey setup

Stay in the [offline workspace](../docs/installation/00-yubikey-setup.md).
Keep the existing golden key. Stop before proceeding to the coordinator
until all four devices pass verification.

## Failure actions

| Failure | Action |
| --- | --- |
| Offline installation fails | Stop before retrieving the key. Prepare corrected code/wheels or OS on the online workstation, transport them and retry offline. |
| pass retrieval or pinentry fails | Check the configured store, GnuPG identity and terminal using level1vault's procedure. Do not replace the entry. |
| No token, multiple tokens or permission failure | Connect one expected device. Check enabled OTP interface and simlun's device-group access. |
| Occupied slot 2 | Verify if it holds the same key. Replace only after reviewing its use and confirming erasure. |
| Interrupted write, touch failure, HMAC or unwrap mismatch | Reinsert and verify using the saved entry. Keep it marked unverified. Report only public metadata and phase. Do not regenerate or continue coordinator setup. |

## Verify or replace an occupied slot

If slot 2 already holds the key, or a write was interrupted, retrieve the same
entry and pipe it to `homelab-hsm verify --label key0`. For deliberate erasure
of a different slot 2 credential, use `homelab-hsm program --label key0 --replace`
and type `replace key0 slot2 and erase existing credential`. A programming access
code requires separate handling. Full CLI behavior belongs to
[homelab-hsm](https://github.com/simlun-ai/homelab-hsm/blob/main/homelab_secrets/SETUP.md).

## Older firmware

Use the updated homelab-hsm checkout and its rebuilt offline bundle. All tokens
must use `HMAC_LT64` and the new 44-byte challenge protocol described in
[yubikey.md](../docs/security/yubikey.md). Keep the existing `yubikey/hsm/golden-1`
entry. Never generate a replacement to resolve a mismatch. For each occupied
slot 2 programmed with the old helper, use the existing explicit `program
--replace` procedure, confirm the physical label, and repeat verification and
`verify-set`. Slot 1 remains untouched.

If a no-touch check receives an immediate response, lift your finger
and wait two seconds before the next probe. Require touch-needed status.
An immediate response or unconfirmed timeout fails the check. Repeat
[verification and independent retrieval](../docs/installation/00-yubikey-setup.md#4-verify-the-complete-set-and-stored-entry).
