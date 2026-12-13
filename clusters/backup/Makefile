.DEFAULT_GOAL := help
SCOPE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
PYTHON ?= python3
HSM_VENV ?= $(HOME)/.local/share/homelab/venvs/hsm
RAM_ROOT ?= /dev/shm
TOOLING := "$(SCOPE)/../common/tooling.py"
TALOSCTL := "$(SCOPE)/bin/talosctl"
KUBERNETES_VERSION := $(shell awk '/^kubernetes:$$/ {getline; print $$2}' "$(SCOPE)/versions.yaml")

.PHONY: help tools check-tools check-kubectl validate schematic-id installer-image iso iso-write
.PHONY: secrets-init install-config-validate install-config-apply install-status smoke-test bootstrap reboot cluster-health storage-inventory storage-wipe
.PHONY: zfs-module-apply zfs-pool-create scheduling-preview scheduling-apply
help:
	@printf '%s\n' 'upgrade TALOS_VERSION=vX.Y.Z: upgrade and verify the installed node'
	@printf '%s\n' 'tools: install the pinned Backup talosctl and kubectl' \
	  'check-tools / check-kubectl: verify the pinned Backup clients' \
	  'validate: validate the public Backup install patch offline with disposable credentials' \
	  'schematic-id SCHEMATIC=path: submit a public schematic and write its ID' \
	  'installer-image SCHEMATIC=path: regenerate the ID and digest-only amd64 installer pin' \
	  'iso: download or verify the pinned amd64 Factory ISO in boot/' \
	  'iso-write DEVICE=/dev/sda: overwrite a USB disk with the verified ISO' \
	  'secrets-init: generate and wrap the Backup Talos identity once' \
	  'install-config-validate / install-config-apply: validate or install using the wrapped identity' \
	  'install-status: verify the encrypted system volumes with an in-memory Talos client' \
	  'smoke-test: run read-only checks against the live Backup installation' \
	  'bootstrap: initialize etcd on the fresh Backup installation' \
	  'reboot: power-cycle backup-cp1 and wait for Talos to verify the new boot' \
	  'cluster-health: check Backup Kubernetes readiness' \
	  'storage-inventory: list live disk IDs, volume signatures, and Talos extensions' \
	  'storage-wipe: erase signatures on the two assigned Seagate disks' \
	  'zfs-module-apply: configure Talos to load the ZFS kernel module' \
	  'zfs-key-enroll / zfs-key-verify: enroll or verify the wrapped Backup ZFS key' \
	  'zfs-key-install: deliver the enrolled key to encrypted EPHEMERAL' \
	  'zfs-status: report pool health, capacity, datasets, and snapshots' \
	  'scheduling-preview / scheduling-apply: preview or apply the Backup node taint patch' \
	  'tofu-tools: acquire pinned OpenTofu for the Backup infrastructure root' \
	  'tofu-key-enroll / tofu-key-verify: enroll or verify the wrapped state key' \
	  'tofu-validate / tofu-plan / tofu-apply: validate or operate Backup infrastructure' \
	  'tofu-state-recover TOFU_RECOVERY_FILE=path: recover retained infrastructure RAM state' \
	  'zfs-pool-create: manually commission the encrypted data mirror on the two blank Seagates'
tools:
	@$(PYTHON) -I -B $(TOOLING) install --tool talosctl --scope "$(SCOPE)"
	@$(PYTHON) -I -B $(TOOLING) install --tool kubectl --scope "$(SCOPE)"
check-tools:
	@$(PYTHON) -I -B $(TOOLING) check --tool talosctl --scope "$(SCOPE)"
check-kubectl:
	@$(PYTHON) -I -B $(TOOLING) check --tool kubectl --scope "$(SCOPE)"

zfs-key-install: check-kubectl

smoke-test: check-tools check-kubectl
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/smoke-tests/run_backup_smoke_tests.py" \
	  --talosctl $(TALOSCTL) --unwrap "$(HSM_VENV)/bin/homelab-unwrap" --ram-root "$(RAM_ROOT)"

validate: check-tools
	@bash -e -o pipefail -c 'release=$$("$$4" -I -B "$$5" "$$3"); \
	  read -r version image <<< "$$release"; \
	  "$$1" gen config backup https://10.10.0.15:6443 \
	  --talos-version "$$version" --kubernetes-version "$$2" \
	  --install-disk /dev/REHEARSAL-DO-NOT-INSTALL \
	  --install-image "$$image" --config-patch-control-plane "@$$3/talos/backup-cp1.yaml" \
	  --config-patch-control-plane "@$$3/talos/patches/zfs-module.yaml" \
	  --config-patch-control-plane "@$$3/talos/patches/workload-scheduling.yaml" \
	  --with-docs=false --with-examples=false --output-types controlplane --output - | \
	  "$$1" validate --mode metal --strict --config /dev/stdin' \
	  bash $(TALOSCTL) "$(KUBERNETES_VERSION)" "$(SCOPE)" "$(PYTHON)" "$(SCOPE)/../../scripts/homelab/talos/install_release.py"

export SCHEMATIC DEVICE
schematic-id:
	@test -n "$$SCHEMATIC" || { echo 'Set SCHEMATIC to a public YAML file (relative to clusters/backup or absolute).' >&2; exit 2; }
	@$(PYTHON) -I -B "$(SCOPE)/../common/schematic.py" -- "$$SCHEMATIC"

installer-image: schematic-id
	@$(PYTHON) -I -B "$(SCOPE)/../common/schematic.py" --installer-image \
	  --arch amd64 --scope "$(SCOPE)" -- "$$SCHEMATIC"

iso:
	@$(PYTHON) -I -B "$(SCOPE)/../common/schematic.py" --iso \
	  --arch amd64 --scope "$(SCOPE)" -- "$(SCOPE)/talos/backup-cp1.schematic.yaml"

iso-write:
	@test -n "$$DEVICE" || { echo 'Set DEVICE to the whole USB disk to overwrite.' >&2; exit 2; }
	@$(PYTHON) -I -B "$(SCOPE)/../common/schematic.py" --write-iso="$$DEVICE" \
	  --arch amd64 --scope "$(SCOPE)" -- "$(SCOPE)/talos/backup-cp1.schematic.yaml"

secrets-init: INSTALL_ACTION := enroll
secrets-init: HSM_TOOL := homelab-wrap
install-config-validate: INSTALL_ACTION := validate
install-config-apply: INSTALL_ACTION := apply
install-status: INSTALL_ACTION := status
bootstrap: INSTALL_ACTION := bootstrap
reboot: INSTALL_ACTION := reboot
cluster-health: INSTALL_ACTION := health
storage-inventory: INSTALL_ACTION := storage-inventory
storage-wipe: INSTALL_ACTION := storage-wipe
zfs-module-apply: INSTALL_ACTION := zfs-module-apply
zfs-pool-create: INSTALL_ACTION := zfs-pool-create
scheduling-preview: INSTALL_ACTION := scheduling-preview
scheduling-apply: INSTALL_ACTION := scheduling-apply
install-config-validate install-config-apply install-status bootstrap reboot cluster-health storage-inventory storage-wipe zfs-module-apply zfs-pool-create scheduling-preview scheduling-apply: HSM_TOOL := homelab-unwrap
secrets-init install-config-validate install-config-apply install-status bootstrap reboot cluster-health storage-inventory storage-wipe zfs-module-apply zfs-pool-create scheduling-preview scheduling-apply: check-tools
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/backup_talos_install.py" \
	  $(INSTALL_ACTION) --talosctl $(TALOSCTL) --hsm-tool "$(HSM_VENV)/bin/$(HSM_TOOL)" \
	  --ram-root "$(RAM_ROOT)"

include $(SCOPE)/../common/upgrade.mk
include $(SCOPE)/../common/zfs.mk

TOFU_INFRA_SCOPE := backup-infrastructure
include $(SCOPE)/../common/tofu.mk
