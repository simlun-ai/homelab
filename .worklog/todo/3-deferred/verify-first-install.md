# Verify the first-install guides

The current Trust and Backup clusters were deployed incrementally. The
[installation guides](../../../docs/installation/README.md) describe one
reviewed apply for each infrastructure and workload root.

On the next suitable clean installation, verify the sequence with blank
storage, new identities and isolated state. Protect production disks,
keys, DNS, ACME accounts and state. Record any missing prerequisites,
operator interventions, both smoke suites and the repeat plans. Treat
[recovery with retained data](../1-planned/prepare-independent-recovery.md) separately.
