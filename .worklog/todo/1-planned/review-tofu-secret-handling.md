# Reconcile OpenTofu secret handling with the security policy

## Next step

The [helper policy](../../../docs/security/helper-implementation.md#workstation-helper)
excludes secrets from environment variables. The [Trust infrastructure runner](../../../scripts/tofu_roots.py)
passes the cert-manager DNS token through `TF_VAR_cert_manager_cloudflare_token`.
Trace which processes receive it during plans, applies and failures.

## Expected follow-ups

- [ ] Review all four roots against the [workstation policy](../../../docs/security/security.md#secret-handling-boundary).
      Decide how to pass sensitive inputs and document any approved
      exception. Keep plaintext off disk, out of arguments and out of logs.
- [ ] Align the runner, helper policy and [cert-manager runbook](../../../runbooks/trust-cert-manager.md#prepare-the-wrapped-token).
      Test subprocess inheritance, output and failure cleanup with
      disposable credentials.
- [ ] Run local CI and verify the affected smoke suites and zero-change
      plans with the operator.
