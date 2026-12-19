# Separate workstation Python tooling from HSM provisioning

## Goal

Manage the shared administration environment from the repository root with
pip and pinned requirements. Keep standalone HSM provisioning offline and
independent. Pause the Garage S3 test during this change.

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
- [x] Confirm the operator workstation setup before resuming Garage verification.

## Outcome

Commit `9af8ac4` in [PR #95](https://github.com/simlun-ai/homelab/pull/95)
delivered the [workstation setup](../../README.md#workstation-python).
The operator can run `make python` without activating a virtualenv.
The Backup task still owns the [Garage persistence check](../../docs/installation/03-backup.md#verify-the-garage-server)
and publication of the encrypted workload state.

## Verification on 2026-12-19

- Fresh and repeat installation passed in disposable Python 3.13 environments.
  The root interpreter imported boto3 1.45.5, PyYAML and the wrapping library.
  Offline pin and dependency checks and public secrets validation passed.
- A direct host run lacked Zsh. Local `CI_MOCK_SWAP=1 make ci` passed in the
  supported BuildKit environment including Bash and Zsh session tests,
  368 parent tests, 77 HSM tests, 6 Transit tests and 14 KMS rehearsal tests.
  Pyright reported no errors or warnings. The checks confirmed that gRPC
  is absent from the shared environment and boto3 is absent from the KMS one.
- The standalone HSM checkout and UPS Ansible dependencies are unchanged.
  Automated tests required no live cluster or physical YubiKey.

### Wheel verification

Verified 17 Linux x86-64 or platform-independent wheels for the 14 pinned
packages against the SHA-256 digests on PyPI. Fresh and repeat installations
passed on Python 3.13. In disposable environments, both pip commands rejected
missing hashes and deliberately incorrect hashes even with the pinned versions
already installed. Both environments still passed `pip check` afterward.
With a single package listed and its dependencies available locally,
each installer installed only the listed package. Local Python 3.14
BuildKit CI passed all 465 tests with `CI_MOCK_SWAP=1 make ci`.
Both GitHub Actions runs for `9af8ac4` passed.

### Operator workstation

- The shared environment at `~/.local/share/homelab/venvs/homelab` ran
  Python 3.13.18 with boto3 1.45.5, PyYAML 6.0.3 and the wrapping library.
  All 77 HSM tests and dependency checks passed. The separate KMS rehearsal
  environment installed successfully. Inventory validation passed for
  22 wrapped records and 6 OpenBao declarations.
- In a fresh Backup admin session, native `kubectl` reported `backup-cp1`
  Ready. The Backup Make target reused the session without another YubiKey
  touch and reported `garage-0` running with zero restarts.
- An ad hoc `make python` check imported boto3 and confirmed the interpreter
  path, then raised `KeyError` on `HOMELAB_SESSION_CLUSTER`.
  [Shell startup](../../scripts/admin_session.sh) clears that variable after
  saving the cluster for the prompt. Clients use `HOMELAB_ADMIN_SESSION`.
