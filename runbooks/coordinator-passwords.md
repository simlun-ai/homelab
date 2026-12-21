# Coordinator administrator passwords

All three Pis have separate wrapped `administrator` passwords in the private
repository. Reuse the selected record across reinstalls. Local console
login passed on `ups-aux` on 2026-11-06. SSH uses the [shared key](coordinator-ssh-key.md).

## Prepare

Use the [workstation setup](ups-coordinator-base-setup.md#workstation-setup)
and an unrecorded local terminal. Run from the homelab root with a verified
YubiKey. Follow the [memory-only policy](../docs/security/security.md#secret-handling-boundary).
Disable terminal recording, shell tracing and clipboard history. Never
suspend or hibernate with secrets in memory. The helper checks paging
and disables dumping. It cannot guarantee Python memory zeroization.

Select one host per command. Substitute `ups-pi` or `ups-metal` for
`ups-aux` as appropriate.

## Apply to an existing coordinator

After [hardening verification](ups-coordinator-base-setup.md#reboot-and-verify),
[load the shared SSH key](coordinator-ssh-key.md#load-before-management-operations)
if needed. Keep a working SSH session open. Verify the destination host
key first. The [password helper](../scripts/homelab/coordinator_password.py)
uses the [SSH names](ups-coordinator-base-setup.md) even with an Ansible
host override.

From the management subnet, apply the saved password after installation
or to restore console access.

```zsh
make -C support/ups password-apply HOST=ups-aux
```

The helper streams the password over host-verified SSH to
`sudo -n /usr/sbin/chpasswd` with no remote terminal and suppressed output.
Keep sudo/PAM input logging disabled.

Verify console login before closing SSH. Record only the outcome.
Ansible leaves the password alone. If interrupted, delivery may have
succeeded. Retry the same record if needed. [Reapplying it](https://manpages.debian.org/trixie/passwd/chpasswd.8.en.html)
can change the salted hash and password age.

## Use during installation or recovery

**This displays the password.** Use only when manual entry is necessary.

```zsh
make -C support/ups password-reveal HOST=ups-aux
```

Type `reveal`, touch the token and enter the result manually at the console
or in Imager. Never redirect, copy into commands or save presets. Close
the terminal afterwards. Clearing the screen cannot erase recorded output.
If Imager may cache credentials, use a disposable initial password and
apply the preserved record after hardening.

## Create once, then preserve

Recover missing, corrupt or mismatched records from a trusted clone.
For a host that has never had a record, prepare a [current private checkout](../docs/security/encrypted-record-storage.md#checkout-and-updates)
and run only for that host.

```zsh
make -C support/ups password-create HOST=ups-aux
```

Touch when prompted. The helper generates a 43-character password from
32 random bytes, wraps it with OTP slot 2 and verifies recovery before
writing ciphertext. It leaves the host and existing records unchanged.
Preserve incomplete files after interruption and inspect before retrying.

Review the [record identifier and filename](../docs/security/yubikey.md#implemented-coordinator-passwords).
Push the ciphertext privately, update the parent pin and refresh recovery
clones. Never commit passwords or hashes. Git retains prior ciphertext.
[Rotation](../docs/security/rotation-and-rollback.md) is a separate operation.
