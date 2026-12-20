# Trust clean reinstall and OpenBao restore experiment

**Status:** Production Raft restore verified on 2026-12-08. The manual R2
backup and isolated Raft import passed on 2026-11-22. See the
[production restore runbook](../../../../../runbooks/trust-openbao-restore.md)
for the repeatable procedure.

Work through one checkpoint at a time. Record the exact commands that worked,
the checkout revision, and a short result at each checkpoint. Keep tokens,
unseal shares, decrypted snapshots, and workload secret values out of logs
and the experiment record.

## 1. Select the scheduled backup

From the reviewed checkout on the Trust operator workstation, list the
production CronJob and its Jobs:

```sh
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='-n openbao get cronjob,jobs' \
  2>&1 | tee /dev/stderr | pbcopy
```

Expect the enabled `openbao-backup` CronJob and a completed Job from the
03:00 Europe/Stockholm schedule. Use the actual Job name with the
[scheduled backup log checks](../../../../../docs/installation/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore).
Record its name, the full restic ID, Raft SHA-256, and the snapshot timestamp
from `BACKUP COMPLETE`. Record the matching scheduled isolated restore receipt
if available. The selected backup must contain the Backup Transit key versions
used by the existing disks.

**Result:** Selected `openbao-backup-29930520`. Its backup, retention, and
repository checks passed. The later job `openbao-backup-29931960` failed
before taking a snapshot when its OpenBao seal-status request received a
connection refusal. The logs had no `BACKUP COMPLETE` receipt.

| Receipt field | Value |
| --- | --- |
| Scheduled job | `openbao-backup-29930520` |
| Raft snapshot time | 2026-11-28 03:00:12 Europe/Stockholm (`1795831212`) |
| Restic snapshot ID | `ccaf1b10c57524b7f12e4d693998b60b399c7ad88dfafa9fca330f16e552f9f1` |
| Raft SHA-256 | `7be5a34ca34a24022c27c6341f72c62e01c4e545bfc40eb4bf01106f3e8ff952` |

The 05:00 isolated restore job, `openbao-restore-29930640`, verified both
restored files and reported `RESTORE PASSED` with the same restic ID,
timestamp and SHA-256. The restored instance was sealed at completion
(snapshot age `7237s`). This confirms the isolated import for this
candidate. The November 29 isolated job, `openbao-restore-29932080`,
selected the same snapshot and stopped at the 24-hour freshness check
(age `93599s`), before resetting the disposable claim. Recovery credentials
and Backup Transit key coverage still need verification before the production
restore.

The operator paused the isolated restore CronJob and confirmed
`SUSPEND=True` and `ACTIVE=0`. Running `openbao-restore-unseal` against
the disposable instance recovered the original wrapped share with the
YubiKey and reported `PASS: OpenBao is initialized and unsealed.`
An authenticated read of `transit/keys/talos-backup` on the isolated instance
returned version 1. The operator recovered the original bootstrap token
through the YubiKey and displayed only the version number.

The restored version 1 decrypted a public test message encrypted by the
production version 1 on 2026-11-29. This confirms matching key material.
The command recovered the wrapped bootstrap token in memory, passed the
plaintext through stdin, and printed only the result. The Backup disk unlock check follows the production restore.

```sh
"${HSM_VENV:-$HOME/.local/share/homelab/venvs/hsm}/bin/python" -I -B - \
  <<'PYTHON' 2>&1 | tee /dev/stderr | pbcopy
import base64
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import trust_clients
import trust_openbao as trust

trust.secrets.harden()
record, key_id = trust.ROOT_TOKEN
trust.secrets.require_private_repository(record=record)
unwrap = trust.secrets.executable(
    Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
)
kubectl = trust.secrets.executable(trust_clients.SCOPE / "bin/kubectl", "kubectl")
kubeconfig = trust_clients.get_kubeconfig(Path("/dev/shm"))
with trust.secrets.hsm_progress_terminal() as tty:
    print("Touch the YubiKey to recover the OpenBao bootstrap token.", flush=True)
    token = trust.secrets.recover_bundle(unwrap, record=record, key_id=key_id, stderr=tty)

with trust_clients.recovery.config.memory_file(kubeconfig) as fd:
    def transit(namespace, tls_options, operation, payload):
        result = subprocess.run(
            [kubectl, "--kubeconfig", f"/proc/self/fd/{fd}", "-n", namespace,
             "exec", "-i", f"pod/{namespace}-0", "-c", "openbao", "--", "sh", "-ec",
             'IFS= read -r BAO_TOKEN; export BAO_TOKEN; '
             'path=$1; shift; '
             'bao read "$@" transit/keys/talos-backup >/dev/null; '
             'exec bao write -format=json "$@" "$path" -',
             "bao", f"transit/{operation}/talos-backup", *tls_options],
            input=token + b"\n" + json.dumps(payload).encode(),
            capture_output=True, pass_fds=(fd,), timeout=45,
        )
        if result.returncode:
            raise SystemExit(f"Transit {operation} failed on {namespace}.")
        return json.loads(result.stdout)["data"]

    plaintext = base64.b64encode(b"Trust OpenBao restore verification").decode()
    ciphertext = transit(
        "openbao", trust.TLS_OPTIONS, "encrypt",
        {"plaintext": plaintext, "key_version": 1},
    )["ciphertext"]
    if not ciphertext.startswith("vault:v1:"):
        raise SystemExit("Production Transit returned an unexpected key version.")
    recovered = transit(
        "openbao-restore", trust.RESTORE_TLS_OPTIONS, "decrypt",
        {"ciphertext": ciphertext},
    )["plaintext"]
    if recovered != plaintext:
        raise SystemExit("Decrypted test message differs from the original.")
    print("PASS: restored Backup Transit v1 decrypted a production test message.")
PYTHON
```


To finish isolated inspection, the operator deleted only the restored pod.
The StatefulSet recreated it on the restored claim. OpenBao 2.7.3 then
reported `initialized: true`, `sealed: true`, `type: shamir`, and
`storage_type: raft`. Exit code 2 was expected for the sealed instance.

```sh
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='-n openbao-restore delete pod openbao-restore-0'
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='-n openbao-restore exec pod/openbao-restore-0 -c openbao -- bao status -format=json'
```

The operator re-enabled the isolated restore CronJob and received
`cronjob.batch/openbao-restore patched`.

```sh
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS="-n openbao-restore patch cronjob openbao-restore --type=merge -p '{\"spec\":{\"suspend\":false}}'"
```

## 2. Prepare recovery before the wipe

- Retrieve the selected snapshot through read-only R2 access with the wrapped
  reader credential and restic password. Verify the snapshot ID and completion
  tag, the saved `metadata.json`, the OpenBao source version, and the Raft
  digest against the receipt. Use protected memory for plaintext. Prove that
  retrieval is independent of the running Trust Kubernetes and OpenBao
  services. Record how to obtain the repository location during recovery.
- Keep the encrypted OpenTofu states and original wrapped records available
  from the workstation. Record the reviewed `main` commit used for
  installation. Exercise Talos and KMS recovery during reinstall, ZFS key
  recovery when unlocking the retained pool, and state decryption in the
  two OpenTofu plans. Use the original OpenBao share and recovery
  administration during the production restore, as exercised in the
  isolated restore.
- Record the existing OpenBao and Zot PVCs, PVs, CSI volume handles and ZFS
  datasets. Prepare a fresh production Raft claim and a rollback plan that
  preserves the old dataset. Decide whether to reattach Zot storage or
  preserve and republish the Backup KMS image. Record its pinned digest.
- Review the [Trust rebuild checklist](../../../../../docs/installation/02-trust.md#trust-pi-rebuild-checklist).
  Confirm the exact OS mirror members, the reset procedure, and the plan to
  keep Backup running while its KMS endpoint is down.

### Workstation restic

On 2026-11-29 the workstation pulled the pinned restic image from Docker
Hub and ran restic 0.18.1 on Linux amd64. This acquisition uses the
image pin shared with the Trust jobs.

```sh
docker run --rm --pull=always \
  "$(jq -er '.restic.image' clusters/trust/tofu-workload/openbao-jobs-tools.json)" version
```

### Read the selected snapshot directly from R2

On 2026-11-29, the workstation used the wrapped R2 reader and restic
password to read the completed snapshot directly from R2. The snapshot ID,
completion tag, timestamp, and Raft digest matched the scheduled backup
receipt. The metadata reported OpenBao 2.7.3. The command executed without
a connection to Kubernetes or OpenBao and kept decrypted files in memory.

The first attempt stopped at URL validation. While Trust was reachable, the
operator loaded the exact `repository` field from the
`openbao-restore-r2` Secret into `R2_REPOSITORY` without displaying it.
The locator is now wrapped and pinned in `secrets/wrapped`; the production
helper recovers it independently of the cluster. The first dump then failed
with the source directory in the paths.
The working command uses `/metadata.json` and `/raft.snap` from the root
of the restic snapshot.

From the homelab root on the workstation:

```sh
"${HSM_VENV:-$HOME/.local/share/homelab/venvs/hsm}/bin/python" -I -B - \
  <<'PYTHON' 2>&1 | tee /dev/stderr | pbcopy
import getpass
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import trust_openbao as trust

snapshot = "ccaf1b10c57524b7f12e4d693998b60b399c7ad88dfafa9fca330f16e552f9f1"
expected_sha = "7be5a34ca34a24022c27c6341f72c62e01c4e545bfc40eb4bf01106f3e8ff952"
image = json.loads(Path(
    "clusters/trust/tofu-workload/openbao-jobs-tools.json"
).read_text())["restic"]["image"]

trust.secrets.harden()
repository = os.environ.get("R2_REPOSITORY") or getpass.getpass("Private R2 repository URL: ")
if not re.fullmatch(
    r"s3:https://[a-f0-9]{32}(?:\.eu)?\.r2\.cloudflarestorage\.com/[a-z0-9-]+(?:/[A-Za-z0-9_-]+)+",
    repository,
):
    raise SystemExit("Expected the existing private R2 restic repository URL.")

unwrap = trust.secrets.executable(
    Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
)
recovered = {}
with trust.secrets.hsm_progress_terminal() as tty:
    for name in ("r2-reader", "restic-password"):
        record, key_id = trust.BACKUP_RECORDS[name]
        trust.secrets.require_private_repository(record=record)
        print(f"Touch the YubiKey to recover {name}.", flush=True)
        recovered[name] = trust.secrets.recover_bundle(
            unwrap, record=record, key_id=key_id, stderr=tty
        )

reader = json.loads(recovered["r2-reader"])
fields = (
    repository.encode(), reader["access-key-id"].encode(),
    reader["secret-access-key"].encode(), recovered["restic-password"].rstrip(b"\n"),
)
if any(not field or b"\n" in field or b"\r" in field for field in fields):
    raise SystemExit("Invalid recovery input.")
credentials = b"\n".join(fields) + b"\n"

def restic(*args):
    result = subprocess.run(
        ["docker", "run", "--rm", "-i", "--read-only", "--pull=never",
         "--entrypoint", "/bin/sh", image, "-ec",
         'for name in RESTIC_REPOSITORY AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY RESTIC_PASSWORD; do '
         'IFS= read -r "$name"; export "$name"; done; '
         'exec restic --no-cache --no-lock -o s3.region=auto "$@"',
         "restic", *args],
        input=credentials, capture_output=True, timeout=120,
    )
    if result.returncode:
        raise SystemExit(f"Read-only restic {args[0]} failed.")
    return result.stdout

rows = json.loads(restic("snapshots", "--json", snapshot))
if (len(rows) != 1 or rows[0]["id"] != snapshot
        or rows[0]["hostname"] != "trust-openbao"
        or "trust-openbao-complete" not in rows[0]["tags"]):
    raise SystemExit("Snapshot does not match the completed Trust backup receipt.")

meta = json.loads(restic("dump", snapshot, "/metadata.json"))
if meta["created_at"] != 1795831212 or meta["sha256"] != expected_sha:
    raise SystemExit("Snapshot metadata differs from the backup receipt.")
if hashlib.sha256(restic("dump", snapshot, "/raft.snap")).hexdigest() != expected_sha:
    raise SystemExit("Raft SHA-256 differs from the backup receipt.")

version = meta["openbao_version"]
if not re.fullmatch(r"v?\d+\.\d+\.\d+", version):
    raise SystemExit("Unexpected OpenBao version in snapshot metadata.")
print(f"PASS: read-only R2 retrieval verified snapshot {snapshot[:8]} and Raft SHA-256. OpenBao {version}.")
PYTHON
```

### Retained production volumes

The live Kubernetes PV inventory showed both production claims using
`trust-zfs-retain` with reclaim policy `Retain`.

| Namespace | PVC | PV and CSI volume handle |
| --- | --- | --- |
| `openbao` | `data-openbao-0` | `pvc-587ad968-6542-4a8c-92ae-70dd09902cb6` |
| `zot` | `zot-pvc-zot-0` | `pvc-b0e2387c-8c9e-4056-869e-7180ed1980c6` |

The isolated `openbao-restore/data-openbao-restore-0` claim uses
`trust-zfs-rehearsal` and reclaim policy `Delete`. OpenEBS reported both
production handles and the isolated handle `Ready`, with pool `trust-data`
and owner `trust-cp1`.

Checked the two retained datasets from the OpenEBS node plugin on Trust.

```sh
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='-n openebs-zfs exec daemonset/zfs-localpv-node -c openebs-zfs-plugin -- /sbin/zfs get -H -o name,property,value encryption,encryptionroot,keystatus trust-data/pvc-587ad968-6542-4a8c-92ae-70dd09902cb6 trust-data/pvc-b0e2387c-8c9e-4056-869e-7180ed1980c6'
```

Both datasets reported `encryption=aes-256-gcm`, `encryptionroot=trust-data`,
and `keystatus=available`.

Verified workstation recovery of the existing wrapped ZFS key.

```sh
make -C clusters/trust zfs-key-verify
```

After YubiKey touch, the command reported
`PASS: wrapped ZFS key recovered as 32 bytes.`

Verified recovery of the wrapped infrastructure OpenTofu state key.

```sh
make -C clusters/trust tofu-key-verify
```

After YubiKey touch, the command reported
`PASS: wrapped Trust OpenTofu AES key recovered.`

Captured both bound PVs and their OpenEBS `ZFSVolume` objects from the old
API. Both had node affinity for `openebs.io/nodeid=trust-cp1` and used ZFS
datasets in `trust-data` with `lz4` compression and a dataset quota.

| Claim | PV capacity | ZFS capacity in bytes |
| --- | --- | --- |
| `zot/zot-pvc-zot-0` | 20 GiB | 21474836480 |
| `openbao/data-openbao-0` | 10 GiB | 10737418240 |

Trust bootstrap and the experiment landed on `main` in
`c238dbf7395e76a31f07bdda98a81f53dabc2501` (PR #75). Record the exact
checkout used once the installation starts.

**Result:** Direct R2 retrieval, the retained PV and ZFS inventory, the
live dataset checks, and wrapped ZFS and infrastructure state key recovery
passed. The rebuild and production restore will exercise the remaining
wrapped recovery material and encrypted state files.

## 3. Reinstall Trust and prepare the restore target

Rebuild from the recorded `main` commit. For this install, use the spare
128 GB SSD pair recorded in the [Trust inventory](../../../../../docs/inventory.md#mirror-assignments).
The workstation showed no partition entries or filesystem types for either
selected SSD. Keep the previous OS mirror intact for rollback and keep the
ZFS pair disconnected during the install. Reconnect it to import and unlock the
existing pool. Reconcile the encrypted infrastructure state against the new
Kubernetes API before the workload state. Record the reviewed OpenTofu plans.

### Reattach Zot

After importing and unlocking `trust-data` and applying the infrastructure
root, confirm the Zot dataset is present and the OpenEBS node label matches
its PV affinity. Before applying the workload root, create the
[Zot reattachment manifest](../../../../../clusters/trust/recovery/zot-retained.yaml) on the rebuilt API.
It reconstructs the `ZFSVolume` and creates a `Retain` PV reserved for Zot's
StatefulSet claim. Its CSI handle points at the existing dataset. The volume
record starts in the captured `Ready` state. Kubernetes assigns the new
claim UID when the StatefulSet creates its claim.

```sh
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS="create -f '$PWD/clusters/trust/recovery/zot-retained.yaml'"
```

After workload apply, expect `zot/zot-pvc-zot-0` to bind to the retained
PV `pvc-b0e2387c-8c9e-4056-869e-7180ed1980c6`. Stop if it binds to a
different PV. After OpenBao is restored and ESO has supplied the publisher
Secret, pull the Backup KMS adapter using the exact image reference in
[`talos-kms.json`](../../../../../clusters/trust/tofu-workload/talos-kms.json).

### Prepare the fresh OpenBao target

Bring up OpenBao 2.7.3 on a newly provisioned Raft claim. Verify
`openbao/data-openbao-0` binds to a different volume handle from the old
`pvc-587ad968-6542-4a8c-92ae-70dd09902cb6` before initializing it. Keep
the old dataset on `trust-data` and record the new handle.

Keep the [old OpenBao volume manifest](../../../../../clusters/trust/recovery/openbao-rollback.yaml)
for rollback. Use it only if deliberately switching the StatefulSet back
to its old claim after quiescing OpenBao and preserving the fresh dataset.
Keep both datasets and the captured volume metadata during recovery.
Keep `openbao` and `openbao-https` Services away from the new pod and hold
the scheduled backup and restore jobs until production verification passes.

**Result (2026-12-08):** The post-rebuild recovery checkout was `30eeb6b`.
Trust returned `Ready` on Talos v1.14.6. The coordinator KMS window was
locked with zero remaining time and an empty authorization list.
`trust-data` imported automatically, both mirror members were `ONLINE`
with zero errors, and the original key loaded from
`file:///var/lib/trust-zfs/keys/data.key`.

Each OpenTofu root recreated 12 resources with zero changes or destroys.
The OpenEBS node label and both retained datasets were verified. Zot bound
to the retained PV `pvc-b0e2387c-8c9e-4056-869e-7180ed1980c6`. Production
OpenBao bound to fresh PV `pvc-b18cff96-5b7e-4934-9563-d30b354a4e05`, and
the previous Raft dataset remained available for rollback. Both CronJobs
were suspended with zero active runs before the import. The encrypted
infrastructure state was published at serial 13 in state commit `23a3574`.

## 4. Restore and validate production OpenBao

For the first production restore, the operator supplied the scheduled
snapshot receipt and the newly bound PV from step 3. The operational
[import command](../../../../../runbooks/trust-openbao-restore.md#import-and-unseal)
now derives those inputs from restic and the live claim.

The helper revalidates the receipt and digest and reads the snapshot in memory.
It checks the new PV, the uninitialized OpenBao version, and the server's
RAM-backed `/tmp` for snapshot staging. It
suspends both CronJobs and waits for held Services to lose their endpoints.
It creates temporary initialization credentials in memory, then uses the
[force-restore API](https://openbao.org/docs/api/system/storage/raft/#force-restore-raft-using-a-snapshot)
to import the selected snapshot. The `PASS` line reports the snapshot ID and
`sealed=true`. Keep the printed list of held Services for reopening traffic.

If initialization ran and the helper stopped, keep the Services and CronJobs
held. Check `make -C clusters/trust openbao-status`. If the import succeeded,
use the source share. If a retry requires a new empty instance, quiesce the
StatefulSet and recreate only the new claim after confirming its exact
handle. Keep the old Raft dataset, its metadata, and the wrapped records.

Unseal with `make -C clusters/trust openbao-unseal`. From the pod, verify
recovery administration and a representative workload secret without
printing its value. Clear the hold marker from each Service printed during
import. For example, clear it from the internal OpenBao Service with:

```sh
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS="-n openbao patch service openbao --type=merge -p '{\"spec\":{\"selector\":{\"homelab.simlun.se/openbao-restore\":null}}}'"
```

Verify ESO can sync a production secret, pull the pinned Backup KMS image
from Zot by digest, exercise an existing Backup Transit key, and verify the
adapter endpoint. Recreate the [backup job credentials](../../../../../docs/installation/trust-openbao-backup-operations.md#configure-the-backup-repository)
and resume the two CronJobs. Record the snapshot ID, Raft digest, seal
transitions, and downstream checks.

**Result (2026-12-08):** The helper verified the selected restic ID and
Raft SHA-256 from the [scheduled backup receipt](#1-select-the-scheduled-backup)
and the source version, OpenBao 2.7.3. It held `openbao`, `openbao-https`
and `openbao-internal`, imported into the fresh PV, and reported
`sealed=true`. The original wrapped share unsealed production. Before
reopening traffic, the original bootstrap token authenticated in the pod
and read the restored Zot publisher entry without printing its value.

After all three Services were reopened, the Zot SecretStore became valid
and the ExternalSecret reached `Ready` on reconciliation. `trust-cp1`
pulled the pinned Zot image by digest. Restored `talos-backup` Transit v1
encrypted and decrypted a test fixture. The `talos-backup` deployment was
`1/1`, its certificate was `Ready`, and the Backup KMS hostname reached
`10.10.0.202:443` with verified TLS and HTTP/2. On 2026-12-11, a
[separate Backup cold boot](../../../../../docs/installation/03-backup.md#verify-backup-kms-after-trust-recovery)
verified that both encrypted system volumes unlocked through the recovered adapter.

The wrapped R2 credentials recreated both Secrets. At the time, the operator
supplied the complete restic locator, including the repository path after
the bucket. Both schedules were resumed and showed `SUSPEND=False`.
The workload plan reported no changes, and encrypted workload state was
published at serial 19 in state commit `0d566c5`.

## 5. Publish the proven restore runbook

The [production restore runbook](../../../../../runbooks/trust-openbao-restore.md)
records the prerequisites, commands, expected outputs, and rollback steps.
Keep troubleshooting history and test receipts in this experiment record.

## 6. Verify backups after the rebuild

The December 9–11 backup pods were evicted because their `tools` volume
exceeded 128 MiB. The December 11 snapshot was already published and the
scheduled isolated restore validated it. [PR #88](https://github.com/simlun-ai/homelab/pull/88)
raised the limit to 256 MiB. Both live CronJob templates showed `256Mi`
and `SUSPEND=False`. The workload plan was clean, and encrypted workload
state was published at serial 20 in state commit `4940989`.

On 2026-12-11, the operator created a one-off Job from each updated
CronJob, waiting for the backup Job to complete before starting the
restore. The backup reported `BACKUP COMPLETE`, `RESTIC RETENTION PASSED`,
and `RESTIC CHECK PASSED`. The isolated restore reported `RESTORE PASSED`
and `sealed=true` with the same snapshot ID, source timestamp, and digest.

| Receipt field | Value |
| --- | --- |
| Backup Job | `openbao-backup-manual-20261211-195247` |
| Restore Job | `openbao-restore-manual-20261211-195401` |
| Source Unix timestamp | `1797018781` |
| Restic snapshot ID | `d3f2979bef01fbb7be7c721661fa9a627aea456b18c1aec7fffad280b1f635ef` |
| Raft SHA-256 | `743774f0b4a769b3452f309c5b6e66c78fa7cf10afd384744fc1661d0cd1b918` |

The one-off pair verified the updated job templates and completed the Trust
recovery exercise. Both schedules are enabled.
