# Move Trust's cert-manager DNS token out of OpenTofu state

## Outcome

[PR #101](https://github.com/simlun-ai/homelab/pull/101) moves the Trust
cert-manager Cloudflare token out of OpenTofu state. OpenTofu still manages
cert-manager and both ACME issuers. The [Trust helper](../../scripts/trust_cert_manager.py)
can populate the `api-token` field of the existing Secret without OpenBao.
The separate `ups-aux` Certbot token is unchanged.

[PR #46](https://github.com/simlun-ai/homelab/pull/46) introduced the Secret
resource. The [migration](../../clusters/trust/tofu/cert-manager.tf) preserved
the live Secret and the [issuer chart](../../clusters/trust/helm/charts/trust-acme-issuers/values.yaml)
still references `trust-cert-manager-cloudflare`.

## Completed work

- [x] Review the [four roots](../../scripts/tofu_roots.py) against the
      [workstation policy](../../docs/security/security.md#secret-handling-boundary).
      Only Trust infrastructure passed the token through
      `TF_VAR_cert_manager_cloudflare_token` during plan and apply. Child
      processes could inherit it. Retain the existing state key socket and
      private tmpfs kubeconfig handling.
- [x] Add a Trust Make target to recover the wrapped token and create or
      update the Secret through the authenticated Kubernetes client.
      Stream the value in memory. Keep it out of arguments, environment
      variables, workstation disk, logs and error output.
- [x] Remove token recovery from the [runner](../../scripts/tofu.py) and
      drop the OpenTofu variable. Preserve the issuer chart's Secret name.
      Use a [removed block](https://opentofu.org/docs/language/resources/syntax/#removing-resources)
      with `destroy = false` for `kubernetes_secret_v1.cert_manager_cloudflare`.
- [x] Update the [helper policy](../../docs/security/helper-implementation.md#workstation-helper),
      [cert-manager runbook](../../runbooks/trust-cert-manager.md), OpenTofu
      and recovery docs. On fresh installs, deliver the Secret after the
      namespace exists and before requesting certificates.
- [x] Test helper delivery, subprocess inheritance, output and failure
      cleanup with disposable credentials. Check Trust smoke coverage.
- [x] Rehearse the ownership change with pinned OpenTofu and run local CI
      after removing the token input.
- [x] Pin [homelab-hsm c26d94f](https://github.com/simlun-ai/homelab-hsm/commit/c26d94ff3166049f38fd445c5db158fe88b8ab80)
      and test the [rotation procedure](../../runbooks/trust-cert-manager.md#rotate-the-dns-token).
      Use `homelab-wrap --rotate` to increment the revision in place
      while keeping the `r1` key ID.
- [x] Review and apply the Trust infrastructure plan with the operator,
      verify the live Secret remains, repeat the plan for zero changes
      and [publish encrypted state](../../runbooks/opentofu.md#review-and-publish-changes).
- [x] [Roll the Cloudflare token](../../runbooks/trust-cert-manager.md#rotate-the-dns-token)
      at the first hidden prompt. Wrap and deliver the new value immediately.
- [x] Add an opt-in Trust DNS-01 integration test with failure diagnostics
      and namespace cleanup. Keep the smoke suites read-only.
- [x] Verify [staging DNS-01 issuance](../../runbooks/trust-cert-manager.md#verify-staging-dns-01)
      with a fresh hostname, push the private record and update the parent pin.
- [x] Review the migration safeguard and retain the `removed` block for recovery.
- [x] Run the affected smoke suites and confirm zero changes on all four
      roots. Record operator results, verify hosted CI and close the worklog
      with the final PR.

## Helper verification

`make -C clusters/trust cert-manager-dns-token` selects the pinned
Trust client. The [helper](../../scripts/trust_cert_manager.py) uses
server-side apply with a dedicated field manager to take over only
`data.api-token`. The [offline tests](../../tests/test_trust_cert_manager.py)
covered disposable inputs, invalid records, child arguments and environment,
suppressed diagnostics and cleanup on failure. The pinned kubectl sent
two updates to a loopback API fixture. The [smoke check](../../clusters/trust/smoke-tests/cluster_services.py)
returned only a presence marker. `CI_MOCK_SWAP=1 make ci` passed.
We have not inspected live field ownership independently.

The [DNS-01 integration test](../../scripts/trust_dns01.py) uses the pinned
Trust client. Against a loopback API fixture it requested a fresh staging
certificate and deleted its namespace on success and on simulated issuance
failure. The [offline tests](../../tests/test_trust_dns01.py) also covered
timeouts, interruptions, failed diagnostics and cleanup errors.
`CI_MOCK_SWAP=1 make ci` passed.

After `make python-tools`, the runbook's Zsh command advanced disposable
records from revision 1 to 2 and 17 to 18. The test used a software
responder and mocked the hidden prompts and swap check. It confirmed one
touch before the two prompts and two touches afterward. A mismatched key
ID and the maximum revision each left the original record intact.
The [upstream HSM workflow](https://github.com/simlun-ai/homelab-hsm/actions/runs/51443452936)
passed with hosted runner swap disabled. Local `CI_MOCK_SWAP=1 make ci`
passed with the updated pin.

## OpenTofu rehearsal

The pinned OpenTofu and Kubernetes provider created a disposable Secret
against a loopback API with encrypted local state on tmpfs. With the new
`removed` block, the plan reported one resource to forget. Plan and apply
only read the Secret. Its contents and identity were unchanged. The
current state no longer contained the resource or fixture value and the
repeat plan was empty. This rehearsal isolated the Secret resource.

All four staged roots passed backend-free validation with the locked
providers. The runner tests checked that Trust init, plan and apply
exclude the legacy environment variable and skip DNS token recovery.
`CI_MOCK_SWAP=1 make ci` passed.

## Live Trust migration

The operator reviewed a plan with only `kubernetes_secret_v1.cert_manager_cloudflare`
to forget. After apply, the Secret retained its UID and resource version,
and `api-token` was populated. Trust infrastructure smoke tests passed and
the repeat plan showed no changes. The operator published encrypted Trust
infrastructure state serial 14 to the private state repository at `d2d71c2`.
Earlier encrypted revisions still contain the original token.
[Branch CI](https://github.com/simlun-ai/homelab/actions/runs/51445020970)
passed at `a0a297d`.

The operator rolled `homelab-trust-cert-manager-dns`, wrapped the new
value and delivered it to Trust. The previous token is revoked.
`make -C clusters/trust integration-test-dns01` issued a staging certificate
for a fresh hostname and deleted the temporary namespace. The operator
pushed the rotated record to `homelab-secrets` on `main`. The parent pin
matches the verified private commit `5e9a13e`.

## Recovery decision

Keep the [removed block](../../clusters/trust/tofu/cert-manager.tf) with
`destroy = false`. Restoring pre-migration state could otherwise cause
OpenTofu to plan deletion of the live Secret. The block has no effect
when the state no longer tracks that resource.

## Final verification

After rotation, the operator ran the combined smoke suites and both
OpenTofu plans on each cluster.

| Cluster | Smoke checks | Infrastructure plan | Workload plan |
| --- | --- | --- | --- |
| Trust | 25/25 passed | No changes | No changes |
| Backup | 36/36 passed | No changes | No changes |

[Branch CI](https://github.com/simlun-ai/homelab/actions/runs/51452289031)
and [PR CI](https://github.com/simlun-ai/homelab/actions/runs/51452303253)
passed at `dba8de3`, including the rotated record pin and the recovery decision.
