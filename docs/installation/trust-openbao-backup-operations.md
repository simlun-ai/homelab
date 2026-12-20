# Operate Trust OpenBao backup and restore

The Trust workload root deploys a backup CronJob in `openbao` and a separate
`openbao-restore` Helm release and CronJob in the `openbao-restore` namespace.
The production OpenBao release keeps its existing values, Service, and Raft
claim. The rehearsal release uses the same chart and single-node Raft configuration
with a separate disposable `trust-zfs-rehearsal` claim, a loopback-only API,
and a namespace-local cert-manager CA.

The backup runs at 03:00 and the restore at 05:00 Europe/Stockholm. The backup
takes a native Raft snapshot and writes it to a private R2 repository with
restic. The restore reads the most recent completed restic snapshot using
the read-only credential and verifies the digest and the original snapshot
timestamp. A missing, future-dated, or at least 24-hour-old snapshot fails the
Job before the target is reset. After an accepted import, the restore Job
confirms that the target is initialized and sealed, then logs the snapshot ID,
source timestamp, age, and digest.

The [workload apply](trust-openbao.md#plan-and-apply) enables both schedules.
For a production rebuild, [suspend the jobs](../../runbooks/trust-openbao-restore.md#hold-the-schedules)
immediately after apply. Keep them suspended through import and verification.

## Configure the backup repository

For a new repository, [provision and pin the records](#provision-a-new-repository)
first. For the existing Trust repository, use the locator, password and R2 access
records from the pinned private submodule. The wrapped locator takes precedence
over a legacy `R2_REPOSITORY` setting. This recreates both Kubernetes Secrets
and leaves the existing restic repository in place.

```sh
git submodule update --init -- secrets/wrapped &&
  make -C clusters/trust openbao-jobs-credentials
```

Expect `Configured openbao/openbao-backup-r2.` and
`Configured openbao-restore/openbao-restore-r2.`
For a new OpenBao instance, [configure snapshot access](#configure-snapshot-access)
after unseal. For a restored instance, follow the
[recovery sequence](../../runbooks/trust-openbao-restore.md#restore-service-and-scheduled-jobs).

### Provision a new repository

In Cloudflare R2, create a dedicated private bucket and two bucket-scoped
S3 credentials. Give the writer Object Read & Write and the reader Object
Read only. Wrap the repository locator, both key pairs, and the restic
password so recovery can work independently of Trust.

Create the password once. If the repository already exists, use its existing
password.

```bash
tools="${HOMELAB_VENV:-$HOME/.local/share/homelab/venvs/homelab}/bin"
openssl rand -base64 32 | tr -d '\n' |
  "$tools/homelab-wrap" --stdin --root-key golden-1 \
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
  tools="${HOMELAB_VENV:-$HOME/.local/share/homelab/venvs/homelab}/bin"
  read -rsp "R2 $role access key ID: " access </dev/tty
  printf '\n'
  read -rsp "R2 $role secret access key: " secret </dev/tty
  printf '\n'
  [ -n "$access" ] && [ -n "$secret" ]
  printf '%s\n%s\n' "$access" "$secret" |
    python3 -c 'import json,sys; a,b=sys.stdin.read().splitlines(); print(json.dumps({"access-key-id":a,"secret-access-key":b}))' |
    "$tools/homelab-wrap" --stdin --root-key golden-1 \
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

Use this one-time procedure for a new repository or when migrating a
deployment that has yet to pin a wrapped locator.

For an existing deployment with a working `openbao-restore-r2` Secret,
capture and wrap its exact locator on the operator workstation. The value
stays in memory during the operation.

```sh
make -C clusters/trust openbao-jobs-repository-capture
```

For initial setup or if the existing Secret is unavailable, enter the R2
bucket URL at the hidden prompt. The helper adds `/trust-openbao` to a bare
bucket URL. Enter the complete restic URL if your repository uses a different
path. Both commands verify the wrapped record by recovering it with the
YubiKey.

```sh
make -C clusters/trust openbao-jobs-repository-enroll
```

Publish only the ciphertext to the private wrapped-record repository. Include
the updated submodule pointer in a homelab PR after the private commit is on
`main`.

```sh
git -C secrets/wrapped add -- trust-openbao-r2-repository-r1.json &&
  git -C secrets/wrapped commit --only -m 'Wrap the Trust R2 repository locator' -- trust-openbao-r2-repository-r1.json &&
  git -C secrets/wrapped push origin main &&
  git add -- secrets/wrapped
```

### Configure snapshot access

After pinning the records for a new deployment, run the
[credential setup above](#configure-the-backup-repository) and bootstrap
the snapshot-only OpenBao identity.

```sh
make -C clusters/trust openbao-backup-auth
```

For a new repository, initialize it once using the pinned backup tools.

```sh
make -C clusters/trust openbao-backup-init-repo
make -C clusters/trust kubectl \
  KUBECTL_ARGS='-n openbao wait --for=condition=complete job/openbao-restic-init --timeout=180s'
```

## Verify a scheduled backup and restore

Use the checks below to inspect a scheduled backup and its isolated rehearsal
restore. The [production restore runbook](../../runbooks/trust-openbao-restore.md)
covers restoring a completed scheduled backup after rebuilding Trust.

Capture each receipt as soon as its Job completes. The 03:00 backup and
05:00 restore run in Europe/Stockholm. Kubernetes can retain a completed
Job after its pod and logs disappear. Open a [Trust admin shell](02-trust.md#open-an-admin-shell)
from the repository root.

```sh
make -C clusters/trust admin-session
```

Inside the session, enter the backup Job's name from the listing. Check
that its status is `Complete`.

```sh
kubectl -n openbao get jobs
printf 'Backup Job name: '
read -r backup_job &&
  kubectl -n openbao logs "job/$backup_job" -c openbao-backup |
  grep -E '^(BACKUP COMPLETE|RESTIC (RETENTION|CHECK) PASSED) id='
```

Repeat for the completed restore. Record the Job names and receipt lines
only. Keep raw logs out of the worklog.

```sh
kubectl -n openbao-restore get jobs
printf 'Restore Job name: '
read -r restore_job &&
  kubectl -n openbao-restore logs "job/$restore_job" -c openbao-restore |
  grep '^RESTORE PASSED id='
```

Match the full restic ID, `created_at` and Raft SHA-256 across the two
receipts. Require `sealed=true` on the restore. A newer backup can exist
before the next restore runs. If a receipt is missing, Job completion
alone cannot identify the snapshot. Capture the next pair of receipts.
For an independent check, [verify the R2 snapshot](../../runbooks/trust-openbao-restore.md#prepare-independent-recovery)
with `openbao-restore-plan` and compare it with a fresh restore receipt.

Look for `RESTIC RETENTION PASSED` and `RESTIC CHECK PASSED` with the
same ID in the backup output. A maintenance failure marks the Job failed
even if `BACKUP COMPLETE` was already logged.
The published snapshot remains available to the restore Job.

Both jobs have a 256 MiB `tools` volume. The backup stages `bao`, `jq`, and
optional `s5cmd` there.
An eviction mentioning `tools` can stop the Job after it publishes a
snapshot. Check the pod's `status.message` when its container logs are
unavailable.

`R2 BUCKET SIZE` logs the total bytes of current objects in the dedicated
R2 bucket before and after pruning, including objects outside the restic
prefix. The listing uses the existing writer credential. If a measurement
fails, the job logs `R2 BUCKET SIZE UNAVAILABLE` and continues maintenance.

After deployment verification, run the [encrypted workload state
publication procedure](trust-openbao.md#publish-encrypted-workload-state).

## Inspect a restored instance or test an upgrade

In a [Trust admin shell](02-trust.md#open-an-admin-shell), pause only the
restore schedule. Production backups continue on their own schedule.
If the schedule was already suspended, check why before changing it.

```sh
kubectl -n openbao-restore patch cronjob openbao-restore --type=json \
  -p='[{"op":"test","path":"/spec/suspend","value":false},{"op":"replace","path":"/spec/suspend","value":true}]' &&
  kubectl -n openbao-restore get cronjob,jobs
```

Confirm `SUSPEND=True` and wait for all restore Jobs, including manual
runs, to finish. Check the [receipt](#verify-a-scheduled-backup-and-restore)
before unsealing. Keep the instance isolated from production clients.

```sh
make -C clusters/trust openbao-restore-unseal &&
  make -C clusters/trust openbao-restore-shell
```

In the shell, run `bao status`. The CLI uses the restore pod's loopback
listener and private CA. Operations that read data require authentication
from the restored snapshot. The shell opens without a token. Keep the
bootstrap token out of the interactive shell. Exit back to the workstation
when finished. **Do not run `openbao-restore-verify` here.** That target
addresses the [production pod](../../runbooks/trust-openbao-restore.md#import-and-unseal).

Use `openbao-restore.json` to change the restore release's pinned chart and
application version independently. The restore CronJob checks that the
running target specification and backup source version match its expected
restore version before deleting the claim. Return to the source version
before resuming the schedule.

The 03:00 backup has a 30-minute start deadline and a 30-minute Job
deadline, leaving time before the 05:00 restore. The restore uses read-only
R2 access without a restic repository lock. Run manual backup and restore
Jobs sequentially, and avoid an active backup when copying the repository
to the offline drive.

### Reseal and resume the restore schedule

After inspection, run this from the checkout root in the Trust admin
shell that paused the schedule. The command checks the isolated pod over
loopback TLS with the rehearsal CA. If unsealed, touch the YubiKey for
the original bootstrap token. The helper sends the token through standard
input to `bao operator seal` in that pod. It resumes the schedule only
after confirming the seal.

```sh
make python <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path("scripts").resolve()))
import trust_openbao_restore as restore

trust = restore.trust
trust.secrets.harden()
cfg = restore.cluster_clients.get_kubeconfig("trust", Path(os.environ["RAM_ROOT"]))
with restore.config.memory_file(cfg) as fd:
    ns = "openbao-restore"
    kube = [str(restore.trust_clients.SCOPE / "bin/kubectl"),
            "--kubeconfig", f"/proc/self/fd/{fd}", "-n", ns]
    cron = restore.kube_json(kube, fd, "get", "cronjob", ns)
    if cron["spec"]["suspend"] is not True or cron.get("status", {}).get("active"):
        raise SystemExit("Expected a suspended, idle restore schedule")
    pod = [*kube, "exec", "pod/openbao-restore-0", "-c", "openbao"]
    tls = trust.RESTORE_TLS_OPTIONS
    if trust.status(pod, fd, tls) == (True, False):
        unwrap = str(Path(sys.executable).with_name("homelab-unwrap"))
        with trust.secrets.hsm_progress_terminal() as tty:
            token = trust.bootstrap_token(unwrap, tty)
        seal = 'IFS= read -r BAO_TOKEN && export BAO_TOKEN && exec bao operator seal "$@"'
        restore.run([*pod, "-i", "--", "sh", "-ec", seal, "seal", *tls],
                    "Seal rehearsal instance", fd=fd, data=token + b"\n")
    if trust.status(pod, fd, tls) != (True, True):
        raise SystemExit("Seal not confirmed. Leave the schedule suspended.")
    print("PASS  openbao-restore-0 initialized and sealed", flush=True)
    patch = json.dumps([
        {"op": "test", "path": "/metadata/uid", "value": cron["metadata"]["uid"]},
        {"op": "test", "path": "/spec/suspend", "value": True},
        {"op": "replace", "path": "/spec/suspend", "value": False},
    ])
    restore.run([*kube, "patch", "cronjob", ns, "--type=json", "-p", patch],
                "Resume restore schedule", fd=fd)
PY
```

If sealing fails, leave the schedule suspended and investigate. Check
the live schedule and production status even if the patch command failed.

```sh
kubectl -n openbao-restore get cronjob,jobs
make -C clusters/trust openbao-status
```

Confirm `SUSPEND=False` and that production OpenBao is initialized and
unsealed. Leave the rehearsal release and claim in place. The next
restore Job replaces the disposable claim.
