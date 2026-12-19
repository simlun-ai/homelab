# Shared workstation interpreters. Bootstrap and Ansible keep their own Python.
HOMELAB_VENV ?= $(HOME)/.local/share/homelab/venvs/homelab
HOMELAB_PYTHON := $(HOMELAB_VENV)/bin/python
KMS_VENV ?= $(HOME)/.local/share/homelab/venvs/kms-rehearsal
KMS_PYTHON := $(KMS_VENV)/bin/python

# Recheck wheel bytes on explicit setup, even for an already installed version.
PIP_INSTALL := -Im pip --isolated --disable-pip-version-check install \
  --only-binary=:all: --no-deps --require-hashes --force-reinstall

.PHONY: check-python-setup
check-python-setup:
	@python3 -IB -c 'import sys; sys.exit(0 if (3, 13) <= sys.version_info[:2] < (3, 15) else "Parent helpers require Python 3.13–3.14")'
	@python3 -IB -c 'from pathlib import Path; import sys; sys.exit("Choose a separate KMS_VENV." if Path(sys.argv[1]).resolve() == Path(sys.argv[2]).resolve() else 0)' \
	  "$(HOMELAB_VENV)" "$(KMS_VENV)"
