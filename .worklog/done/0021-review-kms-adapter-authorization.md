# Review Talos KMS adapter client authorization

- [x] Review the stock Talos client, adapter checks and Transit permissions.
- [x] Document the decision, network requirements and residual risk.
- [x] Check the documentation and local CI results, then stage for review.

## Decision

The operator accepted the [trusted network](../../docs/security/security.md#talos-kms-adapter)
as the client authorization boundary for Backup and the planned Pi and
Metal adapters. The [network requirements](../../docs/network.md#trust-kms-endpoint-readiness)
and [registration procedure](../../runbooks/talos-kms-adapter.md#prepare-the-image-and-backup-registration)
cover source IP preservation.

## Verification

The [Talos v1.14.8 client](https://github.com/siderolabs/talos/blob/v1.14.8/internal/pkg/encryption/keys/kms.go)
presents no client credentials. The [Service](../../clusters/trust/helm/charts/talos-kms/templates/workload.yaml)
uses `externalTrafficPolicy: Local`. The [adapter](../../scripts/homelab/transit_kms_service.py)
checks the source IP and UUID. OpenBao authenticates the adapter and
limits its Transit access to the cluster's key.

This decision required no deployment changes. We skipped the cold boot,
live smoke suites and OpenTofu plans.

Relative links and anchors passed offline checks. The native Trust check
failed with host swap visible. `CI_MOCK_SWAP=1 make ci` passed, including
the [adapter tests](../../tests/kms/test_transit_kms.py) for mismatched
clients and simulated backend failures.
