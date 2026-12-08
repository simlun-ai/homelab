# Operate Trust OpenBao backup and restore

The Trust workload root deploys a backup CronJob in `openbao` and a separate
`openbao-restore` Helm release and CronJob in the `openbao-restore` namespace.
The production OpenBao release keeps its existing values, Service, and Raft
claim. The new release uses the same chart and single-node Raft configuration
with a separate disposable `trust-zfs-rehearsal` claim, a loopback-only API,
and a namespace-local cert-manager CA. The Trust workload configuration
enables both schedules.

The backup runs at 03:00 and the restore at 05:00 Europe/Stockholm. The backup
takes a native Raft snapshot and writes it to a private R2 repository with
restic. The restore reads the most recent completed restic snapshot using
the read-only credential and verifies the digest and the original snapshot
timestamp. A missing, future-dated, or at least 24-hour-old snapshot fails the
Job before the target is reset. After an accepted import, the restore Job
confirms that the target is initialized and sealed, then logs the snapshot ID,
source timestamp, age, and digest.

## Deploy the releases

Run from the homelab checkout root on the Trust operator workstation. Connect
the YubiKey and review the OpenTofu plan. Expect the rehearsal namespace and
two Helm releases to be added, with no changes to production OpenBao.

```sh
make -C clusters/trust tofu-workload-plan
```

```sh
make -C clusters/trust tofu-workload-apply
```

## Configure the backup repository

For the existing Trust repository, use the locator, password, and R2 access
records from the pinned private submodule. The wrapped locator takes precedence
over a legacy `R2_REPOSITORY` setting. This recreates both Kubernetes Secrets
and leaves the existing restic repository in place.

```sh
git submodule update --init -- secrets/wrapped &&
  make -C clusters/trust openbao-jobs-credentials
```

Expect `Configured openbao/openbao-backup-r2.` and
`Configured openbao-restore/openbao-restore-r2.`

### Provision a new repository

In Cloudflare R2, create a dedicated private bucket and two bucket-scoped
S3 credentials. Give the writer Object Read & Write and the reader Object
Read only. Wrap the repository locator, both key pairs, and the restic
password so recovery can work independently of Trust.

Create the password once. If the repository already exists, use its existing
password.

```bash
hsm="${HSM_VENV:-$HOME/.local/share/homelab/venvs/hsm}/bin"
openssl rand -base64 32 | tr -d '\n' |
  "$hsm/homelab-wrap" --stdin --root-key golden-1 \
    --key-id homelab/v1/trust/openbao-backup/restic-password/r1 \
    --output secrets/wrapped/trust-openbao-restic-password-r1.json
```

For the R2 credentials, run the following once with `role=writer`, then
again with `role=reader`. The keys are entered through the terminal and
passed to the wrapper over stdin.

```bash
(
  set -eu
  role=writer
  hsm="${HSM_VENV:-$HOME/.local/share/homelab/venvs/hsm}/bin"
  read -rsp "R2 $role access key ID: " access </dev/tty
  printf '\n'
  read -rsp "R2 $role secret access key: " secret </dev/tty
  printf '\n'
  [ -n "$access" ] && [ -n "$secret" ]
  printf '%s\n%s\n' "$access" "$secret" |
    python3 -c 'import json,sys; a,b=sys.stdin.read().splitlines(); print(json.dumps({"access-key-id":a,"secret-access-key":b}))' |
    "$hsm/homelab-wrap" --stdin --root-key golden-1 \
      --key-id "homelab/v1/trust/openbao-backup/r2-$role/r1" \
      --output "secrets/wrapped/trust-openbao-r2-$role-r1.json"
)
```

Review the private checkout, commit only the three new ciphertext records,
push them to its private `main`, and pin the submodule revision.

```sh
git -C secrets/wrapped status --short --branch
git -C secrets/wrapped add -- trust-openbao-restic-password-r1.json \
  trust-openbao-r2-writer-r1.json trust-openbao-r2-reader-r1.json &&
  git -C secrets/wrapped commit --only -m 'Record wrapped OpenBao backup credentials' -- \
    trust-openbao-restic-password-r1.json trust-openbao-r2-writer-r1.json trust-openbao-r2-reader-r1.json &&
  git -C secrets/wrapped push origin main &&
  git add -- secrets/wrapped &&
  git commit --only -m 'Pin OpenBao backup credentials' -- secrets/wrapped &&
  git push origin HEAD
```

### Enroll the R2 locator

When provisioning a new repository, enter the complete restic locator at
the hidden prompt. Include the repository path after the bucket. Touch the
YubiKey when it flashes to wrap the locator using the shared HSM helper.

```sh
"${HSM_VENV:-$HOME/.local/share/homelab/venvs/hsm}/bin/python" -I -B - <<'PY'
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
from trust_openbao import R2_REPOSITORY_RECORD, repository_locator, secrets

secrets.harden()
record, key_id = R2_REPOSITORY_RECORD
secrets.require_private_repository(record=record)
wrap = secrets.executable(
    Path(sys.executable).with_name("homelab-wrap"), "homelab-wrap"
)
with open("/dev/tty", "w", encoding="utf-8") as terminal:
    entered = getpass.getpass("Private restic locator: ", stream=terminal)
    locator = repository_locator(entered.strip())
    secrets.wrap_bundle(
        locator.encode("ascii"), wrap, record=record, key_id=key_id, stderr=terminal.fileno()
    )
print(f"Wrote wrapped locator {record.name}.")
PY
```

Publish only the ciphertext to the private wrapped-record repository. Include
the updated submodule pointer in a homelab PR after the private commit is on
`main`.

```sh
git -C secrets/wrapped fetch origin main &&
  git -C secrets/wrapped switch --detach FETCH_HEAD &&
  git -C secrets/wrapped add -- trust-openbao-r2-repository-r1.json &&
  git -C secrets/wrapped commit --only -m 'Wrap the Trust R2 repository locator' -- trust-openbao-r2-repository-r1.json &&
  git -C secrets/wrapped push origin HEAD:main &&
  git add -- secrets/wrapped
```

After pinning the records for a new deployment, run the
[credential setup above](#configure-the-backup-repository) and bootstrap
the snapshot-only OpenBao identity.

```sh
make -C clusters/trust openbao-backup-auth
```

For a new repository, initialize it once using the pinned backup tools.

```sh
make -C clusters/trust openbao-backup-init-repo
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS='-n openbao wait --for=condition=complete job/openbao-restic-init --timeout=180s'
```

## Verify a scheduled backup and restore

Use the checks below to inspect a scheduled backup and its isolated rehearsal
restore. The [production restore runbook](../../runbooks/trust-openbao-restore.md)
covers restoring a completed scheduled backup after rebuilding Trust.

After 05:00 Europe/Stockholm, find the Jobs created by the 03:00 backup
and 05:00 restore schedules.

```sh
make -C clusters/trust trust-kubectl KUBECTL_ARGS='-n openbao get cronjob,jobs'
make -C clusters/trust trust-kubectl KUBECTL_ARGS='-n openbao-restore get cronjob,jobs'
```

Use the actual scheduled Job names from the output. Check that both Jobs
completed and that `BACKUP COMPLETE` and `RESTORE PASSED` report the same
restic ID and Raft digest. Check that the restore reports `sealed=true`.
Setup or image-download failures can be inspected in the Job's pod events.

With repository maintenance deployed, the backup also logs
`RESTIC RETENTION PASSED` and `RESTIC CHECK PASSED`. A maintenance
failure marks the Job failed even if `BACKUP COMPLETE` was already logged.
The published snapshot remains available to the restore Job.

`R2 BUCKET SIZE` logs the total bytes of current objects in the dedicated
R2 bucket before and after pruning, including objects outside the restic
prefix. The listing uses the existing writer credential. If a measurement
fails, the job logs `R2 BUCKET SIZE UNAVAILABLE` and continues maintenance.

```sh
make -C clusters/trust trust-kubectl KUBECTL_ARGS='-n openbao logs job/BACKUP_JOB_NAME'
make -C clusters/trust trust-kubectl KUBECTL_ARGS='-n openbao-restore logs job/RESTORE_JOB_NAME'
```

After deployment verification, run the [encrypted workload state
publication procedure](trust-openbao.md#publish-encrypted-workload-state).

## Inspect a restored instance or test an upgrade

Pause the restore schedule and wait for any active restore Job to finish
before inspection or upgrade testing. The backup continues on its own
schedule. The next enabled restore discards the rehearsal claim.

```sh
make -C clusters/trust trust-kubectl \
  KUBECTL_ARGS="-n openbao-restore patch cronjob openbao-restore --type=merge -p '{\"spec\":{\"suspend\":true}}'"
make -C clusters/trust trust-kubectl KUBECTL_ARGS='-n openbao-restore get cronjob,jobs'
```

```sh
make -C clusters/trust openbao-restore-unseal
make -C clusters/trust openbao-restore-shell
```

In the shell, run `bao status`. The CLI uses the restore pod's loopback
listener and private CA. Operations that read data require authentication
from the restored snapshot. The shell opens without a token. Keep the
namespace isolated from production clients. The automatic job uses only
throwaway initialization credentials on the empty rehearsal target and
finishes with the imported data sealed.

Use `openbao-restore.json` to change the restore release's pinned chart and
application version independently. The restore CronJob checks that the
running target specification and backup source version match its expected
restore version before deleting the claim. Return to the source version
and re-enable the restore schedule when upgrade testing is finished.

The 03:00 backup has a 30-minute start deadline and a 30-minute Job
deadline, leaving time before the 05:00 restore. The restore uses read-only
R2 access without a restic repository lock. Run manual backup and restore
Jobs sequentially, and avoid an active backup when copying the repository
to the offline drive.
