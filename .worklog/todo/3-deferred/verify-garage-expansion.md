# Verify Garage storage expansion

## Next step

Review the [growth procedure](../../../runbooks/backup.md#growing-garage-storage)
against the installed Garage version, including the `--single-node`
restriction on layout changes. Prepare disposable claims and a test node
using the [Backup storage design](../../../docs/garage-storage.md).

## Expected follow-ups

- [ ] Record the node ID, layout, bindings, dataset quotas and test object
      checksums. Allow at least 20% pool headroom after growth.
- [ ] Expand metadata and data claims independently. Require in-place
      plans and confirm the original PVs, datasets and new mount capacities.
- [ ] Verify the Garage layout reflects the increased data capacity.
      Restart the pod and check node identity, signed transfers and
      original object checksums. Confirm a repeat plan shows no changes.
- [ ] Record the tested sequence and recovery steps in the runbook.
      Distinguish rehearsal results from production capacity.
