.DEFAULT_GOAL := help
SCOPE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
include $(SCOPE)/../../python.mk

.PHONY: help system-dependencies kms-rehearsal-tools kms-tls-rehearse
help:
	@printf '%s\n' 'Workstation prerequisites and optional Trust KMS checks:' \
	  'make -C support/hsm system-dependencies' \
	  'make python-tools (from the repository root)' \
	  'make -C support/hsm kms-rehearsal-tools (downloads test dependencies)' \
	  'make -C support/hsm kms-tls-rehearse'

system-dependencies:
	@bash "$(SCOPE)/install-system-dependencies.sh"

kms-rehearsal-tools: check-python-setup
	@python3 -m venv "$(KMS_VENV)"
	@PIP_CONFIG_FILE=/dev/null "$(KMS_PYTHON)" $(PIP_INSTALL) -r "$(SCOPE)/kms-rehearsal-requirements.txt"
	@"$(KMS_PYTHON)" -Im pip check

kms-tls-rehearse:
	@"$(KMS_PYTHON)" -IB "$(SCOPE)/../../tests/kms/test_transit_kms.py"
	@"$(KMS_PYTHON)" -IB "$(SCOPE)/kms_tls_rehearsal.py"
	@"$(KMS_PYTHON)" -IB "$(SCOPE)/kms_tls_listener_rehearsal.py"
