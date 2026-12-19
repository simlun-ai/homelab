# Continuous integration

From the repository root:

```sh
git submodule update --init --recursive -- tools/homelab-hsm
make ci
```

Prerequisites: GNU Make and Docker with Buildx/BuildKit. Checks run in Ubuntu
26.04 `linux/amd64` containers with its default Python; ARM hosts need amd64
emulation configured in the builder. No host Python environment is required.
Docker needs network access for base images, the Dockerfile frontend, OS packages,
Python dependencies, the checksum-pinned Helm archive and pinned Trust CLI
downloads during preparation.

`docker-bake.hcl` runs eleven targets in parallel:

| Target | Checks |
| --- | --- |
| `lint` | Pinned Ruff lint and formatting checks across parent Python in `scripts/`, `tests/`, `support/`, `ci/`, and `clusters/`. |
| `typecheck` | Pinned strict Pyright across all parent Python, targeting Python 3.13 on Linux and resolving the pinned HSM library source. |
| `ansible-lint` | Pinned Ansible lint with the `safety` profile across UPS playbooks, tasks, role, and inventory. |
| `helpers` | Installs the offline HSM bundle and online workstation pins in `/opt/homelab`. Checks both sets of pins and runs `pip check` offline. Runs parent unit/integration tests (including interactive Bash and Zsh sessions with disposable clients, native OpenSSL production-certificate trust checks with public test fixtures, Trust KMS envelope vectors, controlled-clock sessions and in-flight race cases) and component unit tests through `make python-test`. Runs Transit tests and both KMS rehearsals in `/opt/kms-rehearsal`. |
| `secrets-validate` | Runs [`make -C secrets validate`](../docs/layout.md#public-secret-inventory) offline. Checks the public inventory, ownership, dependencies, links in both directions, cluster read grants, KMS registrations and declared Transit version lists. |
| `ups` | Pinned Ansible environment, exact tool-version checks, inventory parsing, and all playbook syntax checks through the UPS Makefile. |
| `trust-render` | Verifies the committed Trust node bundle against its native patches. |
| `backup-render` | Verifies the committed Backup node bundle against its native patches. |
| `trust-validate` | Acquires checksum-verified scoped clients, then runs `make -C clusters/trust validate` offline with native strict Talos validation after applying the public patches to a disposable control-plane configuration. |
| `trust-native` | Offline native validation of the public and full install configurations, eight-hour credential issuance and reissuance, and inspection after recovery of a disposable wrapped identity. Uses the HSM library’s public fake responder and a dedicated tmpfs mount. |
| `syntax` | Parent Python compilation and `bash -n`, including standalone support scripts. Checked scripts are not executed. |

Run one target with `docker buildx bake --file docker-bake.hcl --progress=plain helpers`
(substitute `ups` or `syntax`). OS/dependency preparation is cached; Bake always
executes check stages. Checks run with networking disabled. Images remain in the
build cache; nothing is loaded or published.

Only the public code submodule is required. `.dockerignore` allowlists validation
inputs and excludes private records, Git metadata, local environments, and offline
wheelhouses except the pinned HSM bundles.
Both `helpers` and `secrets-validate` assert that `secrets/wrapped` is absent.
The `helpers` stage installs `apache2-utils` and checks for `htpasswd` so
the offline OpenBao seed tests exercise bcrypt with disposable passwords.
It also passes Helm to the [Garage chart tests](../tests/test_garage_chart.py)
through `TEST_HELM`. They render the staged Backup chart offline and check
the server configuration, claim mounts, secret references and Services.
For an isolated inventory check run `docker buildx bake secrets-validate`.
The [source scan](../scripts/homelab/secret_references.py) and the Docker
allowlist include consumer files independently of `usedBy` so CI can catch
unlisted consumers. Keep the two in sync when adding source types.

Tests use public disposable key material and temporary Git fixtures, without a YubiKey,
SSH agent, or coordinator connections. Ansible is parsed and syntax checked;
provisioning, hardware behavior, and deployment verification remain manual.

GitHub Actions initializes only the pinned code submodule, configures Buildx,
disables unprotected swap on the disposable hosted runner, and runs `make ci`.
By default, the Trust native rehearsal and the KMS invalid-identity test run
their real swap admission checks. If the builder cannot swap but still sees
active host swap in `/proc/swaps`, run locally with:

```sh
CI_MOCK_SWAP=1 make ci
```

Only the exact value `1` with active swap visible inside the build mocks
admission in those two disposable tests. With no active swap, both run the
real checks even with the flag set. Swap rejection tests remain active.
The flag does not disable swap or verify the builder's paging policy.

A separate Ubuntu 22.04 job installs workstation packages,
creates the UPS virtualenv with Python 3.13, and checks inventory/playbook syntax.
It selects Python through `actions/setup-python`; the workstation runbook uses
pyenv. No additional credentials or repository secrets are needed.

## Python linting and formatting

Run `make lint` for the same Ruff checks used by `make ci`. Run `make format`
to apply safe fixes and formatting in the same pinned tool image, writing as
your host UID/GID. These targets do not require the code or records submodules.
They check parent Python only; `homelab-hsm` keeps its own configuration and CI.

`pyproject.toml` configures Python 3.13 compatibility, 88-character formatting,
and basic errors, unused code, import ordering, modernization, and common-bug
rules (`E4`, `E7`, `E9`, `F`, `I`, `UP`, `B`), matching the HSM project's policy.
Ruff is pinned to 0.17.2 in its tool stage and enforced by `required-version`.
It is not installed into either operational environment.

## Python type checking

Run `make typecheck` for the same strict Pyright check used by `make ci`.
Like the helper tests, this needs the public code submodule initialized, but
no private records or hardware. `pyproject.toml` covers `scripts/`, `tests/`,
`support/`, `ci/`, and `clusters/`, targeting the minimum Python 3.13 on Linux even though
the check runs in Ubuntu 26.04's Python environment. Extra import paths expose
the pinned HSM source's annotations to check the parent/library boundary;
the component retains its own checking policy and CI.

The build pins Pyright 1.1.414 and Node 24.19.0, matching the HSM pipeline.
It reuses the helper dependency environment; neither tool is installed into
an operational environment. Dependency preparation has network access;
the check itself runs with networking disabled.

## Ansible linting

Run `make ansible-lint` for the same check used by `make ci`. It needs Docker
and Make, without either submodule, SSH credentials, or coordinator access.
The Ubuntu 26.04 tool stage installs `ci/ansible-lint-requirements.txt` alongside
the exact `support/ups/requirements.txt` pins in a separate virtual environment.
Operational environments are unchanged.

The check runs from `support/ups/`, using its `ansible.cfg` and `.ansible-lint`.
It covers `ansible/` and `inventory.yaml` with the `safety` profile; warnings
also fail the build. There is no baseline ignore file or blanket rule skip.
Network access is disabled during linting, and offline mode prevents dependency
installation and schema refreshes. The existing UPS inventory and four playbook
syntax checks remain independent checks; linting does not execute playbooks.

The `helpers` target also executes both TLS rehearsals. The listener rehearsal
uses disposable public fixtures to test identity validation, locked TLS RPCs,
Unix peer denial, expiry and an actual authorized-service restart that drops
TLS and rejects the previous daemon instance. It requires Unix and loopback
sockets in the CI container; no operator credentials or production certificates
are used.
