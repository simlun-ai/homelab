.DEFAULT_GOAL := help
HSM_VENV ?= $(HOME)/.local/share/homelab/venvs/hsm
PYTHON := $(HSM_VENV)/bin/python

.PHONY: help tools check-tools list validate
help:
	@printf '%s\n' 'tools: install the shared offline Python environment' \
	  'list: show the public inventory (VERBOSE=1 adds descriptions and consumer files)' \
	  'validate: check the public wrapped manifest and OpenBao declarations offline'

tools:
	@$(MAKE) --no-print-directory -C ../support/hsm tools HSM_VENV="$(HSM_VENV)"

check-tools:
	@"$(PYTHON)" -I -B -c 'import yaml, homelab_secrets.wrapping' 2>/dev/null || \
	  { echo 'Run make -C secrets tools to install the offline dependencies.' >&2; exit 1; }

list: check-tools
	@"$(PYTHON)" -I -B ../scripts/homelab/secret_inventory.py list $(if $(filter 1,$(VERBOSE)),--verbose)

validate: check-tools
	@"$(PYTHON)" -I -B ../scripts/homelab/secret_inventory.py validate
