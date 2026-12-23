# Move Trust's cert-manager DNS token out of OpenTofu state

Keep the Cloudflare token independently recoverable before OpenBao starts.
OpenTofu will continue to manage cert-manager and both ACME issuers. A
Trust helper will own the contents of the existing
`cert-manager/trust-cert-manager-cloudflare` Kubernetes Secret. Leave the
separate `ups-aux` Certbot token alone.

## Current state

[PR #46](https://github.com/simlun-ai/homelab/pull/46) introduced the
[Secret resource](../../clusters/trust/tofu/cert-manager.tf). The
[issuer chart](../../clusters/trust/helm/charts/trust-acme-issuers/values.yaml)
already specifies the Secret name. The token is still in encrypted Trust
infrastructure state. No live ownership change or rotation has been made.

## Plan

- [x] Review the [four roots](../../scripts/tofu_roots.py) against the
      [workstation policy](../../docs/security/security.md#secret-handling-boundary).
      Only Trust infrastructure passes the token through
      `TF_VAR_cert_manager_cloudflare_token` during plan and apply. Child
      processes can inherit it. Keep the existing state key socket and
      private tmpfs kubeconfig handling.
- [x] Add a Trust Make target to recover the wrapped token and create or
      update the Secret through the authenticated Kubernetes client.
      Stream the value in memory. Keep it out of arguments, environment
      variables, workstation disk, logs and error output.
- [ ] Remove token recovery from the [runner](../../scripts/tofu.py) and
      drop the OpenTofu variable. Preserve the issuer chart's Secret name.
      Use a [removed block](https://opentofu.org/docs/language/resources/syntax/#removing-resources)
      with `destroy = false` for `kubernetes_secret_v1.cert_manager_cloudflare`.
- [ ] Update the [helper policy](../../docs/security/helper-implementation.md#workstation-helper),
      [cert-manager runbook](../../runbooks/trust-cert-manager.md), OpenTofu
      and recovery docs. On fresh installs, deliver the Secret after the
      namespace exists and before requesting certificates.
- [x] Test helper delivery, subprocess inheritance, output and failure
      cleanup with disposable credentials. Check Trust smoke coverage.
- [ ] Rehearse the ownership change with pinned OpenTofu and run local CI
      after removing the token input.
- [ ] With the operator, review the Trust infrastructure plan. Expect
      only the Secret to leave state. Stop on deletion or unrelated
      changes. Apply, verify the live Secret remains, repeat the plan
      for zero changes and [publish encrypted state](../../runbooks/opentofu.md#review-and-publish-changes).
- [ ] Create a separate replacement Cloudflare token scoped to `simlun.se`.
      Wrap it with the YubiKey and deliver it through the new helper.
      Verify [staging DNS-01 issuance](../../runbooks/trust-cert-manager.md#verify-staging-dns-01)
      with a fresh hostname. Keep the old token available for rollback
      until issuance passes and the replacement record and pin are saved.
      Then revoke the old token. Historical encrypted state still contains it.
- [ ] Run the affected smoke suites and confirm zero changes on all four
      roots. Record operator results, review the temporary migration block,
      verify hosted CI and close the worklog with the final PR.

## Helper verification

`make -C clusters/trust cert-manager-dns-token` selects the pinned
Trust client. The [helper](../../scripts/trust_cert_manager.py) uses
server-side apply with a dedicated field manager to take over only
`data.api-token`. The [offline tests](../../tests/test_trust_cert_manager.py)
covered disposable inputs, invalid records, child arguments and environment,
suppressed diagnostics and cleanup on failure. The pinned kubectl sent
two updates to a loopback API fixture. The [smoke check](../../clusters/trust/smoke-tests/cluster_services.py)
returned only a presence marker. `CI_MOCK_SWAP=1 make ci` passed.
Live field ownership and DNS-01 issuance remain unverified.

## Next step

Remove the token input and Secret resource from Trust infrastructure.
Rehearse the non-destructive state change with disposable data before
using the helper on Trust. Keep the existing Cloudflare token active.
