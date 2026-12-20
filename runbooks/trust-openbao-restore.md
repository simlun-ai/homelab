# Restore production OpenBao on Trust

Run these commands from the homelab repository root on the Trust operator
workstation. Use the
[Trust Pi checklist](../docs/installation/02-trust.md#trust-pi-rebuild-checklist)
for the Talos install.

## Prepare independent recovery

Initialize the pinned submodules and install tools while online.
Use `make python-check` to verify an existing environment offline. The pinned `secrets/wrapped`
revision supplies `trust-openbao-r2-repository-r1.json`. The recovery and
job credential commands unwrap that record with the YubiKey. Use the
designated sibling `../homelab-opentofu-state` checkout with both encrypted
Trust state files.

```sh
git submodule update --init -- tools/homelab-hsm secrets/wrapped &&
  make python-tools &&
  make -C clusters/trust tools tofu-tools &&
  git rev-parse HEAD &&
  git -C ../homelab-opentofu-state status --short --branch &&
  docker pull "$(python3 -c 'import json; print(json.load(open("clusters/trust/tofu-workload/openbao-jobs-tools.json"))["restic"]["image"])')"
```

Ensure the wrapped Talos, coordinator KMS, ZFS, OpenTofu state keys,
Cloudflare DNS token, OpenBao and R2 records are available independently
of the running cluster. Include the original
[wrapped Transit test ciphertexts](../docs/security/yubikey.md#transit-recovery-checks)
for every registered key and required version. Backup requires
`trust-openbao-transit-check-talos-backup-v1-r1.json`. If a record is
missing, recover it from the private repository or an independent backup.
**Never generate a replacement during recovery.**

Verify the latest completed backup using the wrapped locator, reader and
restic password. This command works with Trust offline and prints the full
snapshot ID, Raft digest, source timestamp and OpenBao version.

```sh
make -C clusters/trust openbao-restore-plan
```

Record the receipt. Select a snapshot taken after the last required key
creation or rotation. The receipt confirms snapshot integrity. Only the
later decryption checks verify the original key material.
The production restore selects the latest completed backup
again and presents the exact ID before initialization. To restore an earlier
backup, enter its full ID at a local prompt:

```sh
(
  printf '%s' 'Full restic snapshot ID: '
  IFS= read -r OPENBAO_RESTORE_SNAPSHOT && test -n "$OPENBAO_RESTORE_SNAPSHOT" || exit 1
  export OPENBAO_RESTORE_SNAPSHOT
  make -C clusters/trust openbao-restore-plan
)
```

Before shutdown, record both retained claims, their CSI handles, and the
matching datasets. Compare the output with the
[Zot registration manifest](../clusters/trust/recovery/zot-retained.yaml)
and [old Raft registration manifest](../clusters/trust/recovery/openbao-rollback.yaml).
Update the recovery inventory and manifests if the bindings have changed.

```sh
make -C clusters/trust kubectl KUBECTL_ARGS='get pvc,pv -A -o wide'
make -C clusters/trust kubectl KUBECTL_ARGS='-n openebs-zfs get zfsvolumes'
```

Keep Backup running during the Trust outage. Shut down Trust and wait for it
to halt before disconnecting both data drives. Preserve the previous OS mirror
when using a replacement pair.

```sh
make -C clusters/trust shutdown
```

## Rebuild Trust and prepare storage

Install Talos and bootstrap the replacement Kubernetes API using the
[Trust Pi checklist](../docs/installation/02-trust.md#trust-pi-rebuild-checklist).
With the new API ready, install the original pool key on encrypted
`EPHEMERAL` and shut down:

```sh
make -C clusters/trust zfs-key-install &&
  make -C clusters/trust shutdown
```

Reconnect both retained data drives while the Pi is off. Open the window,
power on the Pi, and wait for the Talos dashboard.

```sh
make -C clusters/trust kms-window-open
```

Wait for Kubernetes readiness, then close the coordinator KMS window.

```sh
make -C clusters/trust kubectl KUBECTL_ARGS='wait --for=condition=Ready node/trust-cp1 --timeout=5m' &&
  make -C clusters/trust kms-window-lock &&
  make -C clusters/trust kms-window-status
```

Check automatic pool import and key loading before any manual intervention.
Expect `trust-data` and both mirror members `ONLINE` with zero errors, and
`keystatus=available`.

```sh
"${HOMELAB_VENV:-$HOME/.local/share/homelab/venvs/homelab}/bin/python" -I -B -c '
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import trust_talos_admin as admin
from homelab.talos.maintenance import python_image

scope = Path("clusters/trust").resolve()
admin.secrets.harden()
admin.run_on_node(
    str(scope / "bin/talosctl"),
    str(Path(sys.executable).with_name("homelab-unwrap")),
    Path("/dev/shm"),
    [
        "debug", "--namespace", "cri",
        "--args", "/bin/sh,-ec,"
        "/usr/sbin/chroot /host /usr/local/sbin/zpool status -P trust-data && "
        "/usr/sbin/chroot /host /usr/local/sbin/zfs get keystatus trust-data && "
        "/usr/sbin/chroot /host /usr/local/sbin/zfs get keylocation trust-data",
        python_image(scope),
    ],
)
'
```

If the pool or key is unavailable, inspect the
[existing pool and key](../docs/installation/02-trust.md#verify-trust-data-storage-after-a-reboot)
before continuing. With the pool online, [plan, apply, verify and publish
Trust infrastructure](trust-opentofu-bootstrap.md#3-validate-plan-and-install)
using the existing encrypted state and wrapped records. Review the plan
against the rebuilt API. Stop on any unexpected replacement or destroy.
Return here before applying workloads.

Verify the node label and the retained datasets using the handles in the
reviewed manifests.

```sh
make -C clusters/trust kubectl KUBECTL_ARGS='get nodes -l openebs.io/nodeid=trust-cp1'
make -C clusters/trust kubectl KUBECTL_ARGS='-n openebs-zfs exec daemonset/zfs-localpv-node -c openebs-zfs-plugin -- /sbin/zfs get -r -H -o name,property,value encryptionroot,keystatus trust-data'
```

Register the existing Zot dataset before applying workloads.

```sh
make -C clusters/trust kubectl \
  KUBECTL_ARGS="create -f '$PWD/clusters/trust/recovery/zot-retained.yaml'"
```

[Plan and apply the Trust workload root](../docs/installation/trust-openbao.md#plan-and-apply)
using the original encrypted workload state. Both schedules start enabled.
Return here immediately after apply, including after a partial rollout
that created the jobs. Skip first-time initialization and seeding.

### Hold the schedules

Suspend both CronJobs and check that they have zero active runs. If only
one was created, suspend it individually and [resolve any partial state](../docs/installation/trust-openbao.md#recover-workload-state)
before retrying the apply. Check both schedules again after a retry. Verify Zot
binds to its retained PV and `openbao/data-openbao-0` binds to a fresh
`trust-zfs-retain` PV. Keep production OpenBao uninitialized and preserve
the old Raft dataset.

```sh
make -C clusters/trust kubectl \
  KUBECTL_ARGS="-n openbao patch cronjob openbao-backup --type=merge -p '{\"spec\":{\"suspend\":true}}'" &&
make -C clusters/trust kubectl \
  KUBECTL_ARGS="-n openbao-restore patch cronjob openbao-restore --type=merge -p '{\"spec\":{\"suspend\":true}}'" &&
make -C clusters/trust kubectl KUBECTL_ARGS='get pvc,cronjobs -A'
```

## Import and unseal

This selects the latest completed snapshot and reads the Raft PV from the live
claim. Confirm the snapshot and fresh PV printed at the prompt. The helper
checks the snapshot receipt, digest, OpenBao version, uninitialized claim and
pod tmpfs. It also unwraps the saved Transit test records and checks their
version prefixes before contacting Kubernetes. It suspends jobs and holds
the Services before initialization.

```sh
make -C clusters/trust openbao-restore-production
```

If you selected an earlier backup above, use this command instead and enter
the same full ID:

```sh
(
  printf '%s' 'Full restic snapshot ID: '
  IFS= read -r OPENBAO_RESTORE_SNAPSHOT && test -n "$OPENBAO_RESTORE_SNAPSHOT" || exit 1
  export OPENBAO_RESTORE_SNAPSHOT
  make -C clusters/trust openbao-restore-production
)
```

After the helper reports `sealed=true`, unseal with the original wrapped share.
Verify the bootstrap token, Zot publisher secret and every required Transit
version from inside the pod while the Services are held. Touch the YubiKey
again for each saved test record and the bootstrap token.

```sh
make -C clusters/trust openbao-unseal &&
  make -C clusters/trust openbao-restore-verify
```

Expect a pass for the token and Zot, then a pass for each version in
`recovery.requiredVersions`, including `transit/talos-backup v1`. The
helper only asks Transit to decrypt the original test ciphertexts. A
new key with the same name and version cannot pass. On failure keep the
Services and jobs on hold and check the private record pin and snapshot
selection before proceeding.

## Restore service and scheduled jobs

Remove the hold selector from the Services reported by the helper. The
verified set was `openbao`, `openbao-https` and `openbao-internal`.

```sh
make -C clusters/trust kubectl \
  KUBECTL_ARGS="-n openbao patch service openbao openbao-https openbao-internal --type=merge -p '{\"spec\":{\"selector\":{\"homelab.simlun.se/openbao-restore\":null}}}'"
```

Wait for Zot's ExternalSecret. If the wait fails, inspect the associated
events.

```sh
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n zot wait --for=condition=Ready externalsecret/zot-publisher --timeout=5m'
```

```sh
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n zot get events --field-selector involvedObject.kind=ExternalSecret,involvedObject.name=zot-publisher --sort-by=.lastTimestamp'
```

Pull the pinned Backup KMS image into Talos on Trust.

```sh
make python <<'PY'
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import trust_talos_admin as admin

scope = Path("clusters/trust").resolve()
image = json.loads((scope / "tofu-workload/talos-kms.json").read_text())["image"]
admin.secrets.harden()
admin.run_on_node(
    str(scope / "bin/talosctl"),
    str(Path(sys.executable).with_name("homelab-unwrap")),
    Path("/dev/shm"),
    ["image", "pull", "--namespace", "cri", image],
)
print(f"PASS: Trust pulled {image}")
PY
```

Verify the Backup KMS deployment, certificate and live TLS endpoint.
Use the [Backup KMS check](../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
to verify encrypted volume unlock when resuming Backup.

```sh
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n talos-kms get deployment/talos-backup service/talos-backup certificate/talos-backup' &&
python3 - <<'PY'
import json
import socket
import ssl
from pathlib import Path

pins = json.loads(Path("clusters/trust/tofu-workload/talos-kms.json").read_text())
backup = pins["clusters"]["backup"]
host = backup["hostname"]
context = ssl.create_default_context()
context.set_alpn_protocols(["h2"])
with socket.create_connection((host, 443), timeout=10) as connection:
    with context.wrap_socket(connection, server_hostname=host) as tls:
        peer = tls.getpeername()[0]
        if peer != backup["serviceIP"] or tls.selected_alpn_protocol() != "h2":
            raise SystemExit("Unexpected Backup KMS address or TLS protocol.")
print(f"PASS: {host} reached {peer}:443 with verified TLS and h2.")
PY
```

Recreate the backup writer and restore reader Secrets from the wrapped
records. Then resume the schedules.

```sh
make -C clusters/trust openbao-jobs-credentials
```

```sh
make -C clusters/trust kubectl \
  KUBECTL_ARGS="-n openbao patch cronjob openbao-backup --type=merge -p '{\"spec\":{\"suspend\":false}}'" &&
make -C clusters/trust kubectl \
  KUBECTL_ARGS="-n openbao-restore patch cronjob openbao-restore --type=merge -p '{\"spec\":{\"suspend\":false}}'" &&
make -C clusters/trust kubectl KUBECTL_ARGS='get cronjobs,jobs -A'
```

After resuming both schedules, [check the plan and publish changed workload
state](../docs/installation/trust-openbao.md#publish-encrypted-workload-state).
Reconcile [secret grants](../docs/installation/trust-workload-secrets.md#deploy-and-bootstrap)
against the current inventory. Investigate missing credentials against
the snapshot before making any changes.

Use the [backup and restore checks](../docs/installation/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
to compare post-recovery snapshot and digest receipts. Use scheduled Jobs or
run a one-off backup and isolated restore from the current CronJob templates.
[Verify workloads](../docs/installation/trust-openbao.md#verify-and-publish)
after both scheduled Jobs succeed.

## Stop or roll back

If the helper stops after initialization, keep the Services and CronJobs
held. Check the last helper stage and inspect the seal state before another
import or unseal.

```sh
make -C clusters/trust openbao-status
make -C clusters/trust kubectl KUBECTL_ARGS='get pvc,pv -A -o wide'
```

If a retry needs an empty instance, quiesce OpenBao and verify the exact
fresh claim and CSI handle before recreating that claim. Preserve both Raft
datasets and their volume metadata. To switch back to the old claim, review
the [rollback manifest](../clusters/trust/recovery/openbao-rollback.yaml)
against the retained dataset and binding. Keep client traffic and scheduled
jobs held until the chosen instance is unsealed and verified.
