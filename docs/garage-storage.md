# Garage storage design

Backup uses the same OpenEBS ZFS LocalPV release
and Talos integration as Trust, scoped to `backup-cp1`. The non-default
[`backup-zfs-retain` StorageClass](../clusters/backup/tofu/zfs-localpv.tf)
uses [OpenEBS parameters](https://openebs.io/docs/user-guides/local-storage-user-guide/local-pv-zfs/configuration/zfs-storageclass-parameters)
`poolname=backup-data`, `fstype=zfs`, `compression=lz4`,
`WaitForFirstConsumer`, and `Retain`. LocalPV provisions
a child ZFS filesystem per claim, each inheriting encryption
from `backup-data`. Pool creation and repair remain manual.

The [Backup workload root](../clusters/backup/tofu-workload/garage.tf)
owns two standalone `ReadWriteOnce` claims and passes their names to Helm.
Each can grow independently. OpenTofu sets `wait_until_bound = false` on
both claims so Helm can create the pod that triggers [volume binding](https://kubernetes.io/docs/concepts/storage/storage-classes/#volume-binding-mode).
Both claims can be Pending until Kubernetes schedules that pod.

| Claim | Mount in Garage | Initial request | Contents |
| --- | --- | ---: | --- |
| `garage-meta` | `/mnt/meta` | `64Gi` | Node identity, bucket and key metadata, and the object index |
| `garage-data` | `/mnt/data` | `5Ti` | Object blocks |

Keep at least 20% headroom on `backup-data`. Both
[bound claims](../runbooks/backup-recovery.md#original-garage-bindings)
use quotas without reservations. Check other pool usage before
[growing a claim](../runbooks/backup.md#growing-garage-storage).
[Live expansion](../.worklog/todo/3-deferred/verify-garage-expansion.md) still needs a rehearsal.

Count metadata snapshots when sizing the metadata claim if snapshots are
enabled. Base the Garage node layout on the space available to the data
claim. [Garage recommends fast metadata storage](https://github.com/deuxfleurs-org/garage/blob/v2.4.1/doc/book/reference-manual/configuration.md#metadata_dir-metadata_dir).
This layout puts both datasets on the same node and HDD mirror. [Metadata performance under a backup workload](../.worklog/todo/1-planned/plan-other-backup-coverage.md) remains unmeasured.

Scaling down or uninstalling the Garage release leaves both claims in place.
OpenTofu's `prevent_destroy` guards each PVC while its resource block remains
in the configuration. Preserve those blocks and the namespace. The
[Retain policy](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#retain)
keeps the PV and dataset after claim deletion.
