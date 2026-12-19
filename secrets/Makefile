.DEFAULT_GOAL := help
include ../python.mk

.PHONY: help tools check-tools check-seed-tools list validate check seed
help:
	@printf '%s\n' 'tools: install the shared Python environment and htpasswd' \
	  'list: show the public inventory (VERBOSE=1 adds descriptions and consumer files)' \
	  'validate: check the public wrapped manifest and OpenBao declarations offline' \
	  'check: inspect live OpenBao metadata with a YubiKey' \
	  'seed: create missing generated and derived OpenBao entries with a YubiKey'

tools:
	@$(MAKE) --no-print-directory -C .. python-tools
	@"$(HOMELAB_PYTHON)" -I -B ../clusters/common/tooling.py install --scope . --tool htpasswd

check-tools:
	@"$(HOMELAB_PYTHON)" -I -B -c 'import yaml, homelab_secrets.wrapping' 2>/dev/null || \
	  { echo 'Run make -C secrets tools to install the workstation dependencies.' >&2; exit 1; }

check-seed-tools: check-tools
	@command -v htpasswd >/dev/null || \
	  { echo 'Run make -C secrets tools to install htpasswd.' >&2; exit 1; }

check: check-tools
seed: check-seed-tools
check seed:
	@"$(HOMELAB_PYTHON)" -I -B ../scripts/openbao_secrets.py $@

list: check-tools
	@"$(HOMELAB_PYTHON)" -I -B ../scripts/homelab/secret_inventory.py list $(if $(filter 1,$(VERBOSE)),--verbose)

validate: check-tools
	@"$(HOMELAB_PYTHON)" -I -B ../scripts/homelab/secret_inventory.py validate
