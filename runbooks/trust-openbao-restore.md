# Restore production OpenBao on Trust

Use this runbook to restore a scheduled R2 backup into a fresh OpenBao Raft
claim on a rebuilt Trust cluster. The [December 2026 recovery record](../docs/experiments/trust/openbao-restore.md)
contains the verified snapshot receipt and results. The [Trust installation guide](../docs/installation/02-trust.md)
owns Talos installation and boot recovery.

## Prepare independent recovery

- Record the reviewed homelab checkout and preserve both encrypted Trust
  state files in the private `../homelab-opentofu-state` checkout. Use the
  designated state writer throughout.
- Select a completed scheduled backup and record the full restic snapshot ID,
  Raft SHA-256, source Unix timestamp and OpenBao version. Verify retrieval
  using the read-only R2 credential independently of Trust. Verify that the
  snapshot contains the Transit key versions required by the existing disks.
- Have the exact private restic locator (including the path after the bucket),
  the wrapped R2 reader and writer, the restic password, and the original
  wrapped OpenBao unseal share and bootstrap token available on the operator
  workstation. Have the wrapped Trust Talos, coordinator KMS, ZFS and both
  OpenTofu keys available. Cache the pinned restic image from
  `clusters/trust/tofu-workload/openbao-jobs-tools.json` locally before recovery.
- Record both retained claims, their PV and CSI handles, and the matching ZFS
  datasets. Preserve the previous OS mirror when using a replacement pair.
  Keep Backup running during the Trust outage so it does not depend on a new
  unlock request while the Trust-hosted adapter is unavailable.

## Rebuild Trust and prepare storage

1. Shut down Trust with `make -C clusters/trust shutdown`. Wait for it to
   halt before disconnecting both data drives. Follow the
   [Trust Pi rebuild checklist](../docs/installation/02-trust.md#trust-pi-rebuild-checklist)
   to install Talos and bootstrap the replacement Kubernetes API.
2. With the new API ready, use `make -C clusters/trust zfs-key-install` to
   deliver the original key to encrypted `EPHEMERAL`. Shut down, reconnect
   both retained data drives while powered off, then open the coordinator KMS
   window and cold-boot Trust. Confirm the node is `Ready`, lock the window,
   then [check the existing pool and key](../docs/installation/02-trust.md#verify-trust-data-storage-after-a-reboot).
   Expect `trust-data` and both mirror members `ONLINE` and `keystatus=available`.
   If import or key loading is incomplete, inspect the existing pool and
   local key before proceeding.
3. Use the existing encrypted infrastructure state with `tofu-plan` and
   `tofu-apply`. Review any proposed replacement or destroy. Verify the
   state envelope and publish the infrastructure checkpoint as described in
   the [OpenTofu runbook](trust-opentofu-bootstrap.md#3-validate-plan-and-install).
4. Confirm the OpenEBS node label and check that both retained datasets are
   present and unlocked. Register Zot's retained PV and `ZFSVolume` before
   applying workloads. Review the [recorded manifest](../docs/experiments/trust/openbao-restore/zot-retained.yaml)
   against the actual Zot dataset, node label and claim. Use those current
   values if they have changed since the experiment. From the repository root:

   ```sh
   make -C clusters/trust trust-kubectl \
     KUBECTL_ARGS="create -f '$PWD/docs/experiments/trust/openbao-restore/zot-retained.yaml'"
   ```

5. Plan and apply with the existing encrypted workload state. Review the
   [workload plan and apply procedure](../docs/installation/trust-openbao.md#plan-and-apply).
   Suspend the CronJobs and verify their `SUSPEND=True` and `ACTIVE=0` with
   `get cronjobs,jobs -A`. Keep the fresh production OpenBao uninitialized.

   ```sh
   make -C clusters/trust trust-kubectl \
     KUBECTL_ARGS="-n openbao patch cronjob openbao-backup --type=merge -p '{\"spec\":{\"suspend\":true}}'" &&
   make -C clusters/trust trust-kubectl \
     KUBECTL_ARGS="-n openbao-restore patch cronjob openbao-restore --type=merge -p '{\"spec\":{\"suspend\":true}}'"
   ```

6. With `get pvc -A`, verify that `zot/zot-pvc-zot-0` is bound to the retained
   PV and `openbao/data-openbao-0` is bound to a freshly provisioned
   `trust-zfs-retain` PV. Record the new PV name and confirm it differs from
   the retained OpenBao Raft PV. Preserve the old Raft dataset for rollback.

## Import and unseal

Set `SNAPSHOT_ID`, `RAFT_SHA256`, `SNAPSHOT_CREATED_AT` and `NEW_RAFT_PV`
from the selected receipt and verified binding. Run the production helper
from the homelab root. If `R2_REPOSITORY` is unset, it prompts privately for
the complete locator.

```sh
"${HSM_VENV:-$HOME/.local/share/homelab/venvs/hsm}/bin/python" -I -B \
  docs/experiments/trust/openbao-restore/restore-production.py \
  --snapshot "${SNAPSHOT_ID:?set the full snapshot ID}" \
  --sha256 "${RAFT_SHA256:?set the Raft SHA-256}" \
  --created-at "${SNAPSHOT_CREATED_AT:?set the source Unix timestamp}" \
  --fresh-volume "${NEW_RAFT_PV:?set the fresh Raft PV name}"
```

The helper rechecks the R2 receipt and digest, OpenBao source version,
fresh claim, and pod tmpfs. It suspends the CronJobs and waits for the
production Services to lose their endpoints. It then initializes only the
fresh claim with temporary credentials in memory, imports the snapshot,
and reports `sealed=true`. Record the Services it held.

```sh
make -C clusters/trust openbao-unseal
```

Expect `PASS: OpenBao is initialized and unsealed.` From the production pod,
verify that the restored bootstrap token authenticates and can read a known
workload entry, such as `workload-kv/data/trust/zot/publisher-password`.
Supply the token over Kubernetes exec stdin and discard the read output.

## Restore service and scheduled jobs

1. Remove only the `homelab.simlun.se/openbao-restore` selector entry from
   every Service reported by the helper. The verified set was `openbao`,
   `openbao-https` and `openbao-internal` in the `openbao` namespace:

   ```sh
   make -C clusters/trust trust-kubectl \
     KUBECTL_ARGS="-n openbao patch service openbao openbao-https openbao-internal --type=merge -p '{\"spec\":{\"selector\":{\"homelab.simlun.se/openbao-restore\":null}}}'"
   ```

2. Check that `zot/openbao` SecretStore is `Valid` and wait for the
   `zot/zot-publisher` ExternalSecret to reach `Ready`. Check its events if
   it remains unready after reconciliation. Pull the digest from
   `clusters/trust/tofu-workload/talos-kms.json` using authenticated
   `talosctl image pull --namespace cri` on Trust.
3. Exercise the restored Backup Transit version with a test fixture and
   verify the [adapter deployment and endpoint](../docs/installation/trust-talos-kms.md#configure-openbao-and-deploy).
   The endpoint must present trusted TLS and negotiate HTTP/2. Confirm Backup's
   actual volume unlock during a controlled Backup boot before marking that
   check complete.
4. Recreate the backup writer and restore reader Secrets with
   `make -C clusters/trust openbao-jobs-credentials`, passing `R2_REPOSITORY`
   in the environment from a hidden terminal prompt. Use the existing
   locator, including its repository path. Expect `Configured` for
   `openbao/openbao-backup-r2` and `openbao-restore/openbao-restore-r2`.
   This is the existing restic repository and restored OpenBao policy.
5. Repeat both CronJob patch commands with `spec.suspend=false` and verify
   their schedules.
   Review a clean workload plan and
   [publish the encrypted workload state](../docs/installation/trust-openbao.md#publish-encrypted-workload-state).
   Check the [next scheduled backup and rehearsal restore](../docs/installation/trust-openbao-backup-operations.md#verify-a-scheduled-backup-and-restore)
   for matching snapshot and digest receipts.

## Stop or roll back

- If the helper stops before initialization, resolve the reported problem
  before retrying. If it stops after initialization, keep the Services and
  CronJobs held. Check the last reported helper stage and use
  `make -C clusters/trust openbao-status` to inspect the current seal state
  before attempting another import or unseal.
- If retry requires a new empty instance, quiesce OpenBao and confirm the
  exact fresh claim and CSI handle before recreating that claim. Preserve
  the old Raft dataset, its volume metadata, and the wrapped records.
- To switch deliberately back to the old claim, quiesce OpenBao and preserve
  the newly restored dataset first. Compare the
  [captured rollback manifest](../docs/experiments/trust/openbao-restore/openbao-rollback.yaml)
  with the retained dataset and binding. Keep client traffic and scheduled
  jobs held until the chosen instance is unsealed and verified.
