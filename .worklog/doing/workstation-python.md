# Separate workstation Python tooling from HSM provisioning

## Goal

Manage the shared administration environment from the repository root with
pip and pinned requirements. Keep standalone HSM provisioning offline and
independent. Pause the [Garage S3 test](set-up-backup-and-garage.md) during
this change.

## Plan

- [x] Give the parent repository its own virtualenv and Make targets for
  installation, offline checks and ad hoc Python. Install the pinned HSM
  submodule bundle into it and fetch parent packages including PyYAML and
  boto3 online. Remove the parent YAML wheel.
- [x] Switch all consumers and admin sessions to shared Make definitions.
  Isolate KMS rehearsals and probes. Keep the UPS Ansible environment separate.
- [x] Update CI, tests and operator instructions including recovery setup.
- [x] Exercise installation and repeat installation, offline checks, interpreter
  selection and KMS coverage. Run local CI and stage for review.
- [x] Require SHA-256 hashes and disable dependency resolution for the two
  online installers. Test rejection of missing and incorrect hashes.
- [ ] Confirm the operator workstation setup before resuming Garage verification.

## Next step

Review the unstaged hash changes separately from the staged migration.
After approval and publication, verify
[workstation setup](../../README.md#workstation-python) on the operator
machine and start a fresh admin session. The live Garage persistence check
and publication of its encrypted workload state are still pending.

## Verification on 2026-12-19

- Fresh and repeat installation passed in disposable Python 3.13 environments.
  The root interpreter imported boto3 1.45.5, PyYAML and the wrapping library.
  Offline pin and dependency checks and public secrets validation passed.
- A direct host run lacked Zsh. Local `CI_MOCK_SWAP=1 make ci` passed in the
  supported BuildKit environment including Bash and Zsh session tests,
  366 parent tests, 77 HSM tests, 6 Transit tests and 14 KMS rehearsal tests.
  Pyright reported no errors or warnings. The checks confirmed that gRPC
  is absent from the shared environment and boto3 is absent from the KMS one.
- The standalone HSM checkout and UPS Ansible dependencies are unchanged.
  No live cluster operations or YubiKey tests were run for this change.

### Wheel verification

Verified 17 Linux x86-64 or platform-independent wheels for the 14 pinned
packages against the SHA-256 digests on PyPI. Fresh and repeat installations
passed on Python 3.13. In disposable environments, both pip commands rejected
missing hashes and deliberately incorrect hashes even with the pinned versions
already installed. Both environments still passed `pip check` afterward.
With a single package listed and its dependencies available locally,
each installer installed only the listed package. Local Python 3.14
BuildKit CI passed all 465 tests with `CI_MOCK_SWAP=1 make ci`.
