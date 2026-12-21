.DEFAULT_GOAL := help
ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))

include $(ROOT)/python.mk
HSM_REPO ?= $(ROOT)/tools/homelab-hsm
HSM_PROJECT := $(HSM_REPO)/homelab_secrets

.PHONY: help yubikey-help ups-help ci lint format typecheck ansible-lint
help:
	@printf '%s\n' 'Available scopes: make yubikey-help; make ups-help' \
	  'workstation-tools  Set up local tools for UPS coordinators, Trust and Backup' \
	  'python-tools  Install or update workstation Python dependencies' \
	  'python-check  Verify the environment offline' \
	  'python        Run a Python prompt or read a script from stdin' \
	  'python-test   Run the shared helper and HSM tests' \
	  'Checks: make ci; make lint; make format; make typecheck; make ansible-lint'

.PHONY: workstation-tools
# The secrets installer already sets up and checks the shared Python environment.
workstation-tools:
	@$(MAKE) --no-print-directory -C "$(ROOT)/secrets" tools
	@$(MAKE) --no-print-directory -C "$(ROOT)/support/hsm" kms-rehearsal-tools
	@$(MAKE) --no-print-directory -C "$(ROOT)/support/ups" tools
	@$(MAKE) --no-print-directory -C "$(ROOT)/support/ups" inventory syntax
	@$(MAKE) --no-print-directory -C "$(ROOT)/clusters/trust" tools tofu-tools
	@$(MAKE) --no-print-directory -C "$(ROOT)/clusters/backup" tools tofu-tools

.PHONY: python-tools python-check python python-test require-python
python-tools: check-python-setup
	@test -f "$(HSM_PROJECT)/pyproject.toml" || { echo 'Initialize tools/homelab-hsm or set HSM_REPO to a local checkout.' >&2; exit 2; }
	@python3 -IB "$(HSM_PROJECT)/scripts/offline.py" install --venv "$(abspath $(HOMELAB_VENV))"
	@PIP_CONFIG_FILE=/dev/null "$(HOMELAB_PYTHON)" $(PIP_INSTALL) -r "$(ROOT)/requirements.txt"
	@$(MAKE) --no-print-directory python-check

require-python:
	@test -x "$(HOMELAB_PYTHON)" || { echo 'Run make python-tools first.' >&2; exit 2; }

python-check: require-python
	@"$(HOMELAB_PYTHON)" -IB "$(ROOT)/scripts/check_python.py" "$(HSM_PROJECT)"
	@"$(HOMELAB_PYTHON)" -Im pip check

python: require-python
	@"$(HOMELAB_PYTHON)" -IB

python-test: python-check
	@"$(HOMELAB_PYTHON)" -IB "$(ROOT)/scripts/test_helpers.py"
	@cd "$(HSM_PROJECT)" && "$(HOMELAB_PYTHON)" -IB -m unittest discover -s tests -v

yubikey-help:
	@$(MAKE) --no-print-directory -C "$(ROOT)/support/hsm" help

ups-help:
	@$(MAKE) --no-print-directory -C "$(ROOT)/support/ups" help

ci:
	@test -f "$(ROOT)/tools/homelab-hsm/homelab_secrets/pyproject.toml" || { printf '%s\n' 'Initialize public code: git submodule update --init --recursive -- tools/homelab-hsm' >&2; exit 2; }
	cd "$(ROOT)" && docker buildx bake --file docker-bake.hcl --progress=plain ci

lint:
	cd "$(ROOT)" && docker buildx bake --file docker-bake.hcl --progress=plain lint

format:
	cd "$(ROOT)" && docker buildx bake --file docker-bake.hcl --progress=plain lint-tool
	docker run --rm --network none --user "$$(id -u):$$(id -g)" \
	  --mount "type=bind,src=$(ROOT),dst=/project" \
	  homelab-ruff:local sh -c \
	  'ruff check --fix --no-cache scripts tests support ci clusters && ruff format --no-cache scripts tests support ci clusters'

typecheck:
	@test -f "$(ROOT)/tools/homelab-hsm/homelab_secrets/pyproject.toml" || { printf '%s\n' 'Initialize public code: git submodule update --init --recursive -- tools/homelab-hsm' >&2; exit 2; }
	cd "$(ROOT)" && docker buildx bake --file docker-bake.hcl --progress=plain typecheck

ansible-lint:
	cd "$(ROOT)" && docker buildx bake --file docker-bake.hcl --progress=plain ansible-lint
