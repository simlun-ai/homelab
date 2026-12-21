# 00 - YubiKey setup

Configure the four labelled tokens `key0` through `key3` inside an offline
[level1vault](https://github.com/simlun-ai/level1vault) live OS session. The
[approved setup](../security/yubikey-setup.md) owns the settings. The
[custody policy](../security/golden-key-custody.md) owns generation retention.
No production credential records are created in this step.

**Already programmed?** Use the saved entry to verify each token. Never
replace a key to fix a failed check. For an occupied slot, an interrupted
write or a mismatch, [stop and diagnose it](../../runbooks/yubikey-setup.md).

## 1. Enter the offline workspace and prepare tools

Boot level1vault with networking disconnected and use `start 1` (or the active
pair number). Work as simlun inside its tmux session. Assume `pass` is already
configured in the persistent home. Import the separately prepared repositories
using [level1vault Git transport](https://github.com/simlun-ai/level1vault/blob/main/docs/GIT-BUNDLES.md).

```sh
sudo workspace-transport-import 1 &&
  printf 'Delivery directory name: ' &&
  read -r delivery && test -n "$delivery" &&
  workspace-transport-import-git-bundles "/mnt/workspace/inbox/$delivery/git-bundles"
```

Enter the reported delivery name. The checkouts are
`/mnt/workspace/git/homelab` and `/mnt/workspace/git/homelab-hsm`. Token setup uses
the standalone HSM checkout. Leave the submodules uninitialized. Keep the
workstation offline.

```sh
python3 -B /mnt/workspace/git/homelab-hsm/homelab_secrets/scripts/offline.py \
  install --venv /mnt/workspace/venvs/homelab-hsm &&
  . /mnt/workspace/venvs/homelab-hsm/bin/activate &&
  homelab-hsm --help
```

The installer verifies the committed wheels and runs hardware-free tests.
Stop if either fails. Reinstall after importing updated HSM code.

## 2. Establish or retrieve golden-1

Follow [level1vault's pass custody procedure](https://github.com/simlun-ai/level1vault/blob/main/docs/HSM.md#establish-the-stored-generation-once).
It owns terminal pinentry setup, checking for an existing entry and first-time
generation directly into `pass`. The item is **`yubikey/hsm/golden-1`**, containing
only 40 hex characters representing 20 random bytes, including leading zeros.

Do not generate a replacement after an installation, retrieval, programming or
verification failure. Never display, copy/paste or manually transcribe the key.
Use a local unrecorded terminal with shell tracing disabled. Enable `pipefail`
and stop on every failed pipeline. Keep the session offline throughout.

## 3. Inspect and program one token at a time

Connect only `key0` and inspect it.

```sh
homelab-hsm inspect
```

Compare firmware, serial where available and slot occupancy with the
[inventory](../inventory.md#security-keys). Stop on an unexpected device.
For an empty slot 2, use level1vault's [programming pipeline](https://github.com/simlun-ai/level1vault/blob/main/docs/HSM.md#program-and-verify-from-the-saved-entry)
with `homelab-hsm program --label key0`. For an occupied slot, pipe the
saved entry to `homelab-hsm verify --label key0` and stop on a mismatch.

The CLI reads the key from stdin and physical confirmation from `/dev/tty`.
Type `program key0 slot2` only after checking the label. It refuses occupied
slot 2 by default and never writes slot 1. Programming is followed by three
public-challenge HMAC comparisons and alternating no-touch/touch checks.
Remove your finger during the two-second pause before each no-touch probe.
Responses and derived keys stay in memory. Only public results are printed.

Remove the token and repeat for `key1`, `key2` and `key3`, changing the label.
Verify actual compatibility with both older Standard tokens; software tests do
not establish hardware support.

## 4. Verify the complete set and stored entry

Use the complete [level1vault pipeline](https://github.com/simlun-ai/level1vault/blob/main/docs/HSM.md#program-and-verify-from-the-saved-entry)
to retrieve the saved entry afresh and pipe it to
`homelab-hsm verify-set --labels key0 key1 key2 key3`.
Follow its removal, insertion, label and touch prompts. Repeated serials are
rejected when available. Otherwise check distinct physical labels yourself.
All four devices and software must unwrap the same disposable in-memory record.
Require a pass for all four devices before continuing.

## 5. Record results, replicate and finish

Record both tested Git revisions, OS/Python/package versions, date and operator.
Update [inventory](../inventory.md#security-keys) with observed model, firmware
and serial-to-label mappings. Never save transcripts or secret test values.

Follow level1vault’s [replication and retrieval checks](https://github.com/simlun-ai/level1vault/blob/main/docs/HSM.md#replication-and-acceptance).
Verify the saved entry from independent read-only replicas before relying
on it. Exit all panes and follow `start`’s export and poweroff prompts.

Keep tokens and independent workspace copies at separate
locations, retain required generations, and repeat retrieval checks after changes.
Physical locations remain outside this repository.

Continue with [01 · Main coordinator](01-main-coordinator.md).
