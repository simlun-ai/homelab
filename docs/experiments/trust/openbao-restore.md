# Trust clean reinstall and OpenBao restore experiment

**Status:** In preparation. The manual R2 backup and isolated Raft import
passed on 2026-11-22. This exercise will verify recovery into production
OpenBao after a clean Trust reinstall from a reviewed commit on `main`.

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
[scheduled backup log checks](../../installation/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore).
Record its name, the full restic ID, Raft SHA-256, and the snapshot timestamp
from `BACKUP COMPLETE`. Record the matching scheduled isolated restore receipt
if available. The selected backup must contain the Backup Transit key versions
used by the existing disks.

**Result:** Snapshot selection pending. The latest scheduled job,
`openbao-backup-29931960`, failed before taking a snapshot. Its OpenBao
seal-status request received a connection refusal and the logs had no
`BACKUP COMPLETE` receipt. The previous job, `openbao-backup-29930520`,
completed. Its backup, retention, and repository checks passed.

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
import trust_openbao as trust

trust.secrets.harden()
record, key_id = trust.ROOT_TOKEN
trust.secrets.require_private_repository(record=record)
unwrap = trust.secrets.executable(
    Path(sys.executable).with_name("homelab-unwrap"), "homelab-unwrap"
)
kubectl = trust.secrets.executable(trust.tofu.SCOPE / "bin/kubectl", "kubectl")
kubeconfig = trust.tofu.get_kubeconfig(Path("/dev/shm"))
with trust.secrets.hsm_progress_terminal() as tty:
    print("Touch the YubiKey to recover the OpenBao bootstrap token.", flush=True)
    token = trust.secrets.recover_bundle(unwrap, record=record, key_id=key_id, stderr=tty)

with trust.tofu.recovery.config.memory_file(kubeconfig) as fd:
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
- Verify access to the original wrapped OpenBao unseal share and recovery
  administration, the wrapped Talos and KMS material, the original ZFS key,
  and both encrypted OpenTofu states and their keys. Record the encrypted
  state revisions and the reviewed `main` commit used for installation.
- Record the existing OpenBao and Zot PVCs, PVs, CSI volume handles and ZFS
  datasets. Prepare a fresh production Raft claim and a rollback plan that
  preserves the old dataset. Decide whether to reattach Zot storage or
  preserve and republish the Backup KMS image. Record its pinned digest.
- Review the [Trust rebuild checklist](../../installation/02-trust.md#trust-pi-rebuild-checklist).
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
**Result:** Pending. Review these results and the recovery commands before
authorizing the OS wipe.

## 3. Reinstall Trust and prepare the restore target

Rebuild from the recorded `main` commit. Keep the ZFS pair disconnected
during the OS reset and install. Reconnect it to import and unlock the
existing pool. Reconcile the encrypted infrastructure state against the new
Kubernetes API before the workload state. Record any retained volume
reattachment and the reviewed OpenTofu plans.

Bring up the backup's OpenBao version on the fresh Raft claim. Confirm the
actual claim and backing dataset before touching Raft. Keep production clients
and scheduled backups away from the fresh instance until the restore is verified.

**Result:** Pending.

## 4. Restore and validate production OpenBao

The existing [isolated restore procedure](../../installation/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
is the starting point for developing the production procedure. Record the
exact production command, expected status, and recovery action for each stage
before running it.

The planned sequence is to validate the explicitly selected snapshot again,
initialize and unseal the empty target with temporary in-memory credentials,
import the Raft snapshot, then confirm that the restored server is initialized
and sealed. The [force-restore API](https://openbao.org/docs/api/system/storage/raft/#force-restore-raft-using-a-snapshot)
bypasses the snapshot seal-key consistency check during import. Unseal the
restored server with the original wrapped share. Keep the original wrapped
records and retained Raft dataset available throughout.

Verify recovery administration and a representative workload secret without
printing its value. Verify ESO can sync a production secret, pull the pinned
Backup KMS image from Zot by digest, then exercise an existing Backup Transit
key and verify the adapter endpoint. Record the snapshot ID, Raft digest,
sealed and unsealed results, and downstream checks. Resume production clients
and scheduled jobs after their checks pass.

**Result:** Pending.

## 5. Publish the proven restore runbook

After the production restore and downstream checks pass, write
`runbooks/trust-openbao-restore.md` using the verified commands, prerequisites,
expected outputs, and rollback steps. Link it from the Trust rebuild and backup
operations docs. Keep failed attempts, troubleshooting history, and test
receipts in this experiment record.
