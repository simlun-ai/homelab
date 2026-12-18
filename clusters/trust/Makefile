.DEFAULT_GOAL := help
SCOPE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
PYTHON ?= python3
RAM_ROOT ?= /dev/shm
HSM_VENV ?= $(HOME)/.local/share/homelab/venvs/hsm
.PHONY: help tools check-tools render check-rendered validate admin-inspect smoke-test
help:
	@printf '%s\n' 'upgrade TALOS_VERSION=vX.Y.Z: upgrade and verify the installed node'
	@printf '%s\n' \
	  'tools: install pinned talosctl and kubectl' \
	  'check-tools: verify pinned binaries offline' \
	  'schematic-id SCHEMATIC=path.yaml: write the Image Factory ID to a sibling .id file' \
	  'installer-image SCHEMATIC=path.yaml: resolve and verify the pinned ARM64 installer' \
	  'iso: download or verify the pinned arm64 Factory ISO in boot/' \
	  'iso-write DEVICE=/dev/sda: overwrite a USB disk with the verified ISO' \
	  'admin-session [ADMIN_SHELL=bash|zsh]: open an eight-hour admin shell' \
	  'kubectl KUBECTL_ARGS=...: run pinned kubectl with in-memory cluster credentials' \
	  'render: regenerate committed public Talos YAML' \
	  'check-rendered: verify committed YAML is current' \
	  'validate: validate a disposable control-plane config with the public patches' \
	  'smoke-test: run read-only checks against the live Trust installation' \
	  'install-config-apply: install Talos on the assigned trust-cp1 OS mirror' \
	  'install-config-validate: recover the existing Trust identity and validate the full install config' \
	  'bootstrap: initialize etcd on a fresh Trust installation' \
	  'admin-inspect: recover existing production authority and inspect a fresh client locally' \
	  'reboot: reboot trust-cp1 through UEFI (open the KMS window first)' \
	  'shutdown: request a graceful shutdown of trust-cp1' \
	  'config-preview / config-apply: reconcile the running Trust Talos configuration' \
	  'zfs-key-enroll / zfs-key-verify: enroll or verify the wrapped Trust ZFS key' \
	  'zfs-key-install: deliver the enrolled key to encrypted EPHEMERAL' \
	  'zfs-status: report pool health, capacity, datasets, and snapshots' \
	  'tofu-tools: acquire pinned OpenTofu for the Trust infrastructure root' \
	  'tofu-key-enroll / tofu-key-verify: enroll or verify the wrapped state key' \
	  'tofu-validate / tofu-plan / tofu-apply: validate or operate Trust infrastructure' \
	  'tofu-state-publish [MESSAGE=...]: verify, commit and push encrypted infrastructure state' \
	  'tofu-state-recover TOFU_RECOVERY_FILE=path: recover retained infrastructure RAM state' \
	  'tofu-workload-key-enroll / tofu-workload-key-verify: enroll or verify the workload state key' \
	  'tofu-workload-validate / tofu-workload-plan / tofu-workload-apply: operate Trust workloads' \
	  'tofu-workload-state-publish [MESSAGE=...]: verify, commit and push encrypted workload state' \
	  'tofu-workload-state-recover TOFU_RECOVERY_FILE=path: recover retained workload RAM state' \
	  'openbao-status / openbao-initialize / openbao-unseal: operate Trust OpenBao' \
	  'openbao-restart: replace the production pod and wait for its container' \
	  'openbao-restore-unseal / openbao-restore-shell: inspect a restored backup' \
	  'openbao-jobs-credentials / openbao-backup-auth / openbao-backup-init-repo: set up scheduled backups' \
	  'openbao-jobs-repository-capture / openbao-jobs-repository-enroll: wrap the R2 locator' \
	  'openbao-restore-plan / openbao-restore-production / openbao-restore-verify: recover production OpenBao' \
	  'openbao-kms-create KMS_CLUSTER=<cluster>: enroll a new Transit key with confirmation' \
	  'openbao-kms-auth KMS_CLUSTER=<cluster>: verify the Transit key and configure adapter access' \
	  'openbao-kms-recovery-enroll KMS_CLUSTER=<cluster>: preserve or verify Transit test ciphertexts' \
	  'openbao-eso-preview: preview Backup JWT reader access without changing OpenBao' \
	  'openbao-secrets-bootstrap: configure workload KV and ESO access' \
	  'From the repository root, use make -C secrets check or make -C secrets seed for the OpenBao inventory' \
	  'headlamp-login-token: stream a one-hour Headlamp viewer token to a pipe' \
	  'openbao-ui-token: stream a one-hour OpenBao root token to a pipe' \
	  'openbao-secrets-zot-publisher: stream the Zot publisher password to a pipe' \
	  'kms-enroll / kms-key-verify: create or recover the wrapped trust-cp1 KMS key' \
	  'kms-window-open / kms-window-status / kms-window-lock: control the trust-cp1 KMS window'
tools:
	@$(PYTHON) -I -B "$(SCOPE)/tooling.py" install
check-tools:
	@$(PYTHON) -I -B "$(SCOPE)/tooling.py" check
render:
	@$(PYTHON) "$(SCOPE)/render.py" render
check-rendered:
	@$(PYTHON) "$(SCOPE)/render.py" check

smoke-test: check-talosctl check-kubectl
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/smoke-tests/run_smoke_tests.py" --ram-root "$(RAM_ROOT)"

admin-inspect: check-tools check-rendered
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_talos_admin.py" inspect \
	  --talosctl "$(SCOPE)/bin/talosctl" --ram-root "$(RAM_ROOT)" \
	  --unwrap "$(HSM_VENV)/bin/homelab-unwrap"

.PHONY: kms-enroll kms-key-verify kms-window-open kms-window-status kms-window-lock
kms-enroll: check-tools
kms-enroll: KMS_ACTION := enroll
kms-key-verify: KMS_ACTION := verify
kms-window-open: KMS_ACTION := open
kms-window-status: KMS_ACTION := status
kms-window-lock: KMS_ACTION := lock
kms-enroll kms-key-verify kms-window-open kms-window-status kms-window-lock:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_kms_node_operator.py" \
	  $(KMS_ACTION) \
	  --talosctl "$(SCOPE)/bin/talosctl" --wrap "$(HSM_VENV)/bin/homelab-wrap" \
	  --unwrap "$(HSM_VENV)/bin/homelab-unwrap"

.PHONY: kms-probe-seal kms-probe-unseal
kms-probe-seal kms-probe-unseal:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_kms_tls_check.py" $(patsubst kms-probe-%,%,$@)

validate: check-tools check-rendered
	@bash -o pipefail -c 'talosctl="$$1"; shift; "$$talosctl" gen config trust-install-rehearsal https://trust-install-rehearsal.invalid:6443 \
	  --install-disk /dev/REHEARSAL-DO-NOT-INSTALL \
	  "$$@" --with-docs=false --with-examples=false --output-types controlplane --output - | \
	  "$$talosctl" validate --mode metal --strict --config /dev/stdin' bash "$(SCOPE)/bin/talosctl" \
	  --config-patch-control-plane "@$(SCOPE)/talos/rendered/trust-cp1.yaml"

.PHONY: install-config-validate
install-config-validate: check-tools check-rendered
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_talos_config.py" \
	  --talosctl "$(SCOPE)/bin/talosctl" --validate-install --unwrap "$(HSM_VENV)/bin/homelab-unwrap"

.PHONY: install-config-apply
install-config-apply: check-tools check-rendered
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_talos_config.py" \
	  --talosctl "$(SCOPE)/bin/talosctl" --apply-install --unwrap "$(HSM_VENV)/bin/homelab-unwrap"

export SCHEMATIC DEVICE
.PHONY: schematic-id
schematic-id:
	@test -n "$$SCHEMATIC" || { echo 'Set SCHEMATIC to a public YAML file (relative to clusters/trust or absolute).' >&2; exit 2; }
	@$(PYTHON) -I -B "$(SCOPE)/../common/schematic.py" -- "$$SCHEMATIC"

.PHONY: installer-image
installer-image: schematic-id
	@$(PYTHON) -I -B "$(SCOPE)/../common/schematic.py" --installer-image --arch arm64 --scope "$(SCOPE)" -- "$$SCHEMATIC"

.PHONY: iso iso-write
iso:
	@$(PYTHON) -I -B "$(SCOPE)/../common/schematic.py" --iso \
	  --arch arm64 --scope "$(SCOPE)" -- "$(SCOPE)/talos/trust-cp1-early-network.schematic.yaml"

iso-write:
	@test -n "$$DEVICE" || { echo 'Set DEVICE to the whole USB disk to overwrite.' >&2; exit 2; }
	@$(PYTHON) -I -B "$(SCOPE)/../common/schematic.py" --write-iso="$$DEVICE" \
	  --arch arm64 --scope "$(SCOPE)" -- "$(SCOPE)/talos/trust-cp1-early-network.schematic.yaml"

include $(SCOPE)/../common/kubectl.mk
include $(SCOPE)/../common/admin-session.mk
include $(SCOPE)/../common/zfs.mk

include $(SCOPE)/../common/tofu.mk

.PHONY: bootstrap reboot shutdown config-preview config-apply
bootstrap reboot shutdown: check-tools
config-preview config-apply: check-talosctl
bootstrap reboot shutdown config-preview config-apply: check-rendered
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_talos_admin.py" \
	  $@ --talosctl "$(SCOPE)/bin/talosctl" --ram-root "$(RAM_ROOT)" \
	  --unwrap "$(HSM_VENV)/bin/homelab-unwrap"

.PHONY: openbao-status openbao-initialize openbao-unseal openbao-restart
openbao-status openbao-initialize openbao-unseal openbao-restart: check-tools
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_openbao.py" \
	  $(patsubst openbao-%,%,$@) --ram-root "$(RAM_ROOT)"

.PHONY: headlamp-login-token
headlamp-login-token:
	@$(MAKE) --no-print-directory check-tools >&2
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_headlamp.py" --ram-root "$(RAM_ROOT)"

export R2_REPOSITORY KMS_CLUSTER OPENBAO_RESTORE_SNAPSHOT
.PHONY: openbao-kms-create openbao-kms-auth openbao-kms-recovery-enroll
openbao-kms-create openbao-kms-auth openbao-kms-recovery-enroll:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_openbao_kms.py" \
	  $(patsubst openbao-kms-%,%,$@)

.PHONY: openbao-restore-unseal openbao-restore-shell
.PHONY: openbao-backup-auth openbao-jobs-credentials openbao-backup-init-repo

.PHONY: openbao-eso-preview openbao-secrets-bootstrap
.PHONY: openbao-jobs-repository-enroll openbao-jobs-repository-capture
openbao-restore-unseal openbao-restore-shell openbao-backup-auth openbao-jobs-credentials openbao-backup-init-repo openbao-eso-preview openbao-secrets-bootstrap openbao-jobs-repository-capture: check-tools
openbao-restore-unseal openbao-restore-shell openbao-backup-auth openbao-jobs-credentials openbao-backup-init-repo openbao-eso-preview openbao-secrets-bootstrap openbao-jobs-repository-capture openbao-jobs-repository-enroll:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_openbao.py" \
	  $(patsubst openbao-%,%,$@) --ram-root "$(RAM_ROOT)"

.PHONY: openbao-restore-plan openbao-restore-production openbao-restore-verify
openbao-restore-production openbao-restore-verify: check-tools
openbao-restore-plan openbao-restore-production openbao-restore-verify:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_openbao_restore.py" \
	  $(patsubst openbao-restore-%,%,$@) --ram-root "$(RAM_ROOT)"

.PHONY: openbao-ui-token openbao-secrets-zot-publisher
openbao-ui-token:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_openbao_credentials.py" ui-token

openbao-secrets-zot-publisher:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_openbao_credentials.py" zot-publisher

include $(SCOPE)/../common/upgrade.mk
