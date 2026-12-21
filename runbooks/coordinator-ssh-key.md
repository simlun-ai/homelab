# Shared coordinator SSH key

All three coordinators use the same Ed25519 key for `administrator`.
It is separate from the GitHub identity. The public key and wrapped
private key are committed. Access is verified on `ups-aux`.

## Load before management operations

Use the [workstation setup](ups-coordinator-base-setup.md#workstation-setup)
and a trusted local OpenSSH agent. Never forward the agent or persist
imported keys. If needed, start an agent in the same shell with
`eval "$(ssh-agent -s)"`. From the homelab root, load the key once.

```zsh
make -C support/ups ssh-key-load
```

Follow the YubiKey prompts. The helper matches the public key, pipes the
private key directly to `ssh-add -t 1h -` and checks signing. Ansible and
password delivery repeat the agent check automatically. Use Make to keep
that preflight. Avoid other `IdentityFile` directives for these hosts.

- Check a missing or interrupted load with `make -C support/ups ssh-key-check`.
  Reload only if needed. The key stays usable for one hour even if you
  unplug the YubiKey. Keep the [workstation protections](../docs/security/security.md#secret-handling-boundary)
  in place throughout.
- When finished, run `make -C support/ups ssh-key-unload` to remove only
  this identity. Stop a dedicated agent with `eval "$(ssh-agent -k)"`.
  Existing SSH sessions and the [KMS boot window](../docs/security/coordinator-sessions.md#separate-lifetimes)
  remain active until closed or expired.

## Authorize on the Pis

For new cards, select the [public key](../support/ups/coordinator_ed25519.pub)
in Imager. Follow [first boot and SSH verification](ups-coordinator-base-setup.md#first-boot-and-trusted-ssh-access).
Routine updates reuse this key.

**Migrating an existing Pi from another key** — Bootstrap replaces the
entire `authorized_keys` file. Keep the old administrative session open.
Use the [selected Pi's SSH name](ups-coordinator-base-setup.md) in both
commands. Load the shared key and use trusted SSH access to append it.

```zsh
ssh-copy-id -i support/ups/coordinator_ed25519.pub administrator@ups-aux.k8s-aux.lundmark.internal
```

Test a new connection using only the shared key. This ignores SSH aliases,
so use a resolvable name or address with an independently verified host key.

```zsh
ssh -F /dev/null -o StrictHostKeyChecking=yes -o BatchMode=yes \
  -o IdentitiesOnly=yes -o ForwardAgent=no \
  -i support/ups/coordinator_ed25519.pub administrator@ups-aux.k8s-aux.lundmark.internal true
```

Only after success, continue with [bootstrap and hardening](ups-coordinator-base-setup.md#bootstrap-and-hardening).
Retest the new connection before closing the old one or rebooting.

## Recovery

- Missing public key with intact ciphertext — Run `make -C support/ups ssh-key-public`.
  Touch the YubiKey to restore the public half. Existing files are protected.
- Interrupted creation — The helper writes ciphertext first. Preserve and
  inspect incomplete files. Restore the public key only if the record authenticates.
- Mismatch or lost workstation — Restore a matching pair from trusted
  history or a recovery clone independently of Trust and OpenBao. Verify
  host keys and load the original credential.

## Generate once

Skip this for reinstalls and recovery. For a genuinely new identity,
[prepare the private checkout](../docs/security/encrypted-record-storage.md#checkout-and-updates)
and [token](coordinator-passwords.md#prepare), then run from the homelab root.

```zsh
make -C support/ups ssh-key-create
```

Touch to wrap and verify the passphrase-less private key in memory.
Creation refuses to overwrite either file and leaves hosts unchanged.
Push `secrets/wrapped/coordinators-ssh-ed25519.json` in the private
repository first. Commit the new submodule pin and
`support/ups/coordinator_ed25519.pub` together in the parent and refresh
recovery clones. [Rotation](../docs/security/rotation-and-rollback.md)
requires updating all three Pis.

References include [OpenSSH agent operations](https://man.openbsd.org/ssh-add),
[public IdentityFile selection](https://man.openbsd.org/ssh_config#IdentityFile)
and [OpenSSH serialization](https://cryptography.io/en/50.0.1/hazmat/primitives/asymmetric/serialization/).
