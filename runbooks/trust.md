# Operate Trust

For a reinstall, failed disk or lost data, start with
[Trust recovery](trust-recovery.md). For a running node, use the
[admin shell](#open-an-admin-shell).

## Open an admin shell

Reuse the Trust shell while its countdown is active. To start one after
[workstation setup](../docs/installation/02-trust.md#prepare-the-operator-workstation), run from the
repository root in a regular terminal.

```zsh
make -C clusters/trust admin-session
```

Touch the YubiKey once. When the prompt shows `[trust,7h59m]` or a
similar countdown, check the node. Run the full suite only on a complete
installation.

```zsh
kubectl get nodes && talosctl version
```

Expect `trust-cp1` and no further touches for these commands. Use a
separate terminal for another cluster. Type `exit` to remove this session's
credentials. Your shell's normal history settings apply.
See [interactive admin sessions](../docs/security/security.md#interactive-admin-sessions)
for Bash and Zsh selection, expiry and separate authorization.

Run `make -C clusters/trust cert-ttl` to [check certificate lifetimes and renewal dates](cert-ttl.md).

## Smoke test the running installation

From the operator workstation on the Trust LAN, use the [scoped tools and
workstation Python environment](../docs/installation/02-trust.md#prepare-the-operator-workstation) and the
existing wrapped Trust identity. Each command reuses an active Trust
session or prompts for a YubiKey touch.

| When to run | Command | Coverage |
| --- | --- | --- |
| After the infrastructure root is ready | `make -C clusters/trust smoke-test-infrastructure` | Talos, Kubernetes, ZFS, LocalPV, MetalLB, cert-manager, Metrics Server and coordinator KMS TLS. The boot window can stay locked. |
| After the workload root is ready | `make -C clusters/trust smoke-test-workload` | OpenBao, scheduled backup and restore, ESO, certificate publication, Zot, Headlamp and the Backup KMS adapter. |
| Routine verification | `make -C clusters/trust smoke-test` | Both suites in one session with one summary. |

On a fresh install the workload checks require a successful scheduled
backup and isolated restore. A manual Job does not count. See
[verify a scheduled backup and restore](trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore).

All checks must pass. Any failure returns a nonzero exit status.
The infrastructure suite checks the [eight-hour Kubernetes admin
certificate policy](../docs/security/security.md#kubernetes-admin-certificates).

After changing the cert-manager DNS token, run the separate
[DNS-01 integration test](trust-cert-manager.md#verify-staging-dns-01).
It creates a temporary namespace and requests a staging certificate.

## Reconcile the running Talos configuration

On the operator workstation, preview the full configuration for the
installed `trust-cp1`. Touch the YubiKey for the existing Trust identity.

```zsh
make -C clusters/trust config-preview
```

The target checks the committed render, generates the full configuration
in memory and verifies the authenticated node UUID and MD system disk.
It validates the configuration in strict metal mode and asks Talos to
dry-run any changes without a reboot. Review the field names against the
repository diff. Values stay private. Investigate any unexpected
differences before applying.

After review, apply the full configuration and check the new credentials.

```zsh
make -C clusters/trust config-apply &&
  make -C clusters/trust smoke-test
```

Apply repeats the preview checks, skips an unchanged configuration and
reads back any changes after a no-reboot apply. If Talos rejects a change,
investigate before retrying. Use the [installation procedure](../docs/installation/02-trust.md#apply-the-trust-install-configuration)
only for maintenance mode.

## Inspect ZFS storage

Run `make -C clusters/trust zfs-status` for a read-only report on pool
health, capacity, scrubs, resilvering, dataset usage, keys and snapshots.
Outside a Trust admin session, touch the YubiKey for the Talos identity.
After a reboot, [verify automatic import and unlock](#verify-trust-data-storage-after-a-reboot).

## Prepare the coordinator

[Check the coordinator and authorize TLS if needed](main-coordinator.md#authorize-and-verify-the-locked-tls-listener).
Require a working SSH identity, active TLS and both RPCs reporting locked
before opening a boot window.

## Console and boot verification

Keep the UEFI microSD inserted and the installer removed. Set both OS
SSDs ahead of PXE in UEFI.
UEFI identifies the USB adapters, so confirm the physical drive mapping.

After a complete shutdown, follow the [homelab startup sequence](startup.md).
To cold-boot Trust alone, [prepare the coordinator](#prepare-the-coordinator)
and open the window immediately before powering on. For a planned reboot,
follow the same command with `make -C clusters/trust reboot`. If installation
already opened a window, skip to the console checks.

```zsh
make -C clusters/trust kms-window-open
```

Watch the console. If a reboot request loses its connection, inspect the
Pi before retrying. For `FailedPrecondition: KMS locked`, check
`make -C clusters/trust kms-window-status`, reopen with the original key
and let Talos retry. The window lasts at most one hour. Check early DNS
and time sync if unlock stalls.

Once both system volumes unlock, close the window and confirm zero time
remaining and an empty authorization list.

```zsh
make -C clusters/trust -j1 kms-window-lock kms-window-status
```

During initial installation or a rebuild, return to the step that requested
the boot. Defer OpenBao unseal and workload checks until that procedure calls
for them.

On an intact installation, keep the existing etcd database. [Verify the node](../docs/installation/02-trust.md#verify-the-installed-node)
and [data mirror](#verify-trust-data-storage-after-a-reboot), then
[unseal OpenBao](trust-openbao-initialize.md#unseal-and-verify) and run
`make -C clusters/trust smoke-test`.

### Verify Trust data storage after a reboot

Before manual import or key loading, run the [read-only report](#inspect-zfs-storage).

```zsh
make -C clusters/trust zfs-status
```

Require `trust-data` and both members `ONLINE`, zero errors, and
`keystatus=available` on the encryption root. A successful command alone
does not establish pool health. If the pool or key is missing, stop.
Capture the report and console, check the ZFS extension, `/dev/zfs` and
[local key](../docs/installation/02-trust.md#install-the-trust-zfs-key-on-the-pi) before any intervention.

On a rebuild or first commissioning, also check the [ZFS properties](#inspect-trust-zfs-properties-with-talos-debug)
below. Once infrastructure is installed, use `make -C clusters/trust smoke-test-infrastructure`
for routine verification.

### Inspect Trust ZFS properties with Talos debug

In a [Trust admin shell](#open-an-admin-shell), check the encryption root,
key location and effective compression with the pinned maintenance image.
Keep stdin open while `talosctl debug` runs.

```zsh
debug_image=$(make -s --no-print-directory python <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, str(Path("scripts").resolve()))
from homelab.talos.maintenance import python_image
print(python_image(Path("clusters/trust")))
PY
) &&
  talosctl debug --namespace cri \
    --args '/usr/sbin/chroot,/host,/usr/local/sbin/zfs,get,-r,"encryption,encryptionroot,keystatus,keylocation,compression",trust-data' \
    "$debug_image"
```

Require `aes-256-gcm`, encryption root `trust-data`, an available key
and root key location `file:///var/lib/trust-zfs/keys/data.key`.

## Trust installer schematic and ZFS

The [Trust OS schematic](../clusters/trust/talos/trust-cp1-zfs.schematic.yaml)
includes the Pi's early network arguments and the `siderolabs/zfs` extension.
The [public node patches](../clusters/trust/talos/patches/nodes/trust-cp1/zfs-module.yaml)
load the ZFS kernel module. The install targets use the digest-pinned ARM64
image for this schematic from [`talos/release.json`](../clusters/trust/talos/release.json).

Only when changing the schematic, regenerate its ID from the reviewed YAML.

```zsh
make -C clusters/trust schematic-id SCHEMATIC=talos/trust-cp1-zfs.schematic.yaml
```

Image Factory returns the ID of its canonical representation. Commit the
generated `trust-cp1-zfs.schematic.id` alongside any schematic change. Use
the [shared Talos upgrade](talos-upgrade.md) to roll out changes
to the installed image and update the reinstall pin after verification. If the
running node predates the ZFS module patch, [preview and apply the full
configuration](#reconcile-the-running-talos-configuration).

### Verify early networking in the installer

For a changed installer, use the digest-only ARM64 image under review as
`image`. This check uses Docker and `llvm-objcopy` to inspect the UKI
without running the installer.

```bash
(
  set -euo pipefail
  : "${image:?Set image to the ARM64 installer reference under review}"
  schematic=clusters/trust/talos/trust-cp1-zfs.schematic.yaml
  expected=$(sed -n 's/^    - \(ip=.*\)$/\1/p' "$schematic")
  test -n "$expected"
  work=$(mktemp -d)
  container=
  trap 'if test -n "$container"; then docker rm "$container" >/dev/null; fi; rm -rf -- "$work"' EXIT

  docker pull --platform linux/arm64 "$image"
  container=$(docker create --platform linux/arm64 "$image")
  docker cp "$container:/usr/install/arm64/vmlinuz.efi" "$work/vmlinuz.efi"
  llvm-objcopy --dump-section ".cmdline=$work/cmdline" \
    "$work/vmlinuz.efi" "$work/copied.efi"
  tr -d '\000' < "$work/cmdline" | tr ' ' '\n' | grep -Fx -- "$expected"
)
```
