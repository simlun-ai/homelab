HSM_VENV ?= $(HOME)/.local/share/homelab/venvs/hsm
RAM_ROOT ?= /dev/shm
export TALOS_VERSION

.PHONY: upgrade
upgrade:
	@test -n "$$TALOS_VERSION" || { printf '%s\n' 'Set TALOS_VERSION=vX.Y.Z.' >&2; exit 2; }
	@test -f "$(SCOPE)/talos/upgrade.yaml" || { printf '%s\n' 'This cluster does not have an enrolled Talos upgrade profile yet.' >&2; exit 2; }
	@$(MAKE) --no-print-directory check-tools
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../common/upgrade.py" \
	  --scope "$(SCOPE)" --version "$$TALOS_VERSION" --ram-root "$(RAM_ROOT)" \
	  --unwrap "$(HSM_VENV)/bin/homelab-unwrap"
