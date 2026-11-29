.DEFAULT_GOAL := help
SCOPE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
PYTHON ?= python3

.PHONY: help check-tools
help:
	@printf '%s\n' 'upgrade TALOS_VERSION=vX.Y.Z: upgrade after the cluster upgrade profile and tool pins are enrolled'

check-tools:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" check --tool talosctl --scope "$(SCOPE)"

include $(SCOPE)/../common/upgrade.mk
