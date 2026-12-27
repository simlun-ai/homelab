.DEFAULT_GOAL := help
SCOPE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
include $(SCOPE)/../../python.mk
PYTHON := $(SCOPE)/.venv/bin/python
ANSIBLE_PLAYBOOK := $(SCOPE)/.venv/bin/ansible-playbook
export ANSIBLE_CONFIG := $(SCOPE)/ansible.cfg
export ANSIBLE_LOCAL_TEMP := $(SCOPE)/.ansible/tmp
export HOST
export ASK_BECOME_PASS
export ACME_EMAIL ?= acme@simlun.se

.PHONY: help system-dependencies tools check-tools inventory syntax bootstrap verify harden verify-hardening diff apply nut-install verify-nut
help:
	@printf '%s\n' \
	  'Usage: make -C support/ups TARGET [HOST=ups-aux]' \
	  '' \
	  'Workstation setup' \
	  '  system-dependencies     Install OS packages' \
	  '  tools                   Install and verify the coordinator tools' \
	  '  check-tools             Verify the installed coordinator tools' \
	  '  inventory               Show the Ansible inventory' \
	  '  syntax                  Syntax-check the playbooks' \
	  '' \
	  'Coordinator SSH key' \
	  '  ssh-key-load            Load the wrapped key into the local SSH agent for one hour' \
	  '  ssh-key-check           Check that the local agent can use the coordinator key' \
	  '  ssh-key-unload          Remove the coordinator key from the local agent' \
	  '  ssh-key-create          Generate and wrap the shared key once' \
	  '  ssh-key-public          Recover the public key from the wrapped record' \
	  '  Load the key before managing a coordinator or opening the Trust KMS window.' \
	  '' \
	  'Coordinator management' \
	  '  nut-install             Install local UPS monitoring on ups-aux without shutdown' \
	  '  verify-nut              Check local UPS monitoring and report telemetry on ups-aux' \
	  '  cert-ttl                Report TLS validity, TTL and expected renewal' \
	  '  bootstrap / verify      Configure or verify the base setup' \
	  '  harden / verify-hardening' \
	  '                          Apply or verify hardening' \
	  '  diff / apply            Preview or apply bootstrap and hardening with diffs' \
	  '  password-create / password-reveal / password-apply' \
	  '                          Manage wrapped console passwords' \
	  '  HOST must be ups-aux, ups-pi, or ups-metal for host operations.' \
	  '  ASK_BECOME_PASS=1 is for initial bootstrap only.' \
	  '' \
	  'Trust KMS and ACME on ups-aux' \
	  '  kms-stage               Install and verify the locked local service' \
	  '  kms-tls-authorize       Authorize TLS and twice-daily renewal checks' \
	  '  kms-renewal-status      Show timer, workspace and job status' \
	  '  kms-renewal-check       Run the authorized due-only check now' \
	  '  kms-renewal-smoke       Verify automatic renewal and live TLS' \
	  '  kms-renewal-stop        Clear renewal credentials and keep TLS active' \
	  '  kms-tls-status          Show TLS authorization status' \
	  '  kms-tls-check           Check TLS and locked RPCs from the workstation' \
	  '  kms-restart             Restart the service and clear in-memory authorization' \
	  '  kms-acme-tools          Install the ACME tools' \
	  '  kms-acme-status         Show saved production certificate fingerprint and expiry' \
	  '  kms-acme-state          Manage wrapped ACME state' \
	  '                          ACME_EMAIL overrides the contact for new accounts' \
	  '                          ACME_ENVIRONMENT=staging|production' \
	  '                          ACME_STATE_MODE=init|recover|recreate|import' \
	  '' \
	  'Runbooks' \
	  '  runbooks/ups-coordinator-base-setup.md' \
	  '  runbooks/coordinator-ssh-key.md' \
	  '  runbooks/coordinator-passwords.md'

system-dependencies:
	@bash "$(SCOPE)/install-system-dependencies.sh"

tools:
	@python3 "$(SCOPE)/check-tools.py" --python-only
	@python3 -m venv "$(SCOPE)/.venv"
	@"$(PYTHON)" -m pip install --disable-pip-version-check -r "$(SCOPE)/requirements.txt"
	@"$(PYTHON)" -m pip check
	@"$(PYTHON)" "$(SCOPE)/check-tools.py"

check-tools:
	@test -x "$(PYTHON)" || { printf '%s\n' 'Run make -C support/ups tools first.' >&2; exit 2; }
	@"$(PYTHON)" "$(SCOPE)/check-tools.py"

inventory: check-tools
	@"$(SCOPE)/.venv/bin/ansible-inventory" -i "$(SCOPE)/inventory.yaml" --graph

syntax: check-tools
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --syntax-check "$(SCOPE)/ansible/playbooks/bootstrap.yaml"
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --syntax-check "$(SCOPE)/ansible/playbooks/verify.yaml"
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --syntax-check "$(SCOPE)/ansible/playbooks/harden.yaml"
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --syntax-check "$(SCOPE)/ansible/playbooks/verify-hardening.yaml"
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --syntax-check "$(SCOPE)/ansible/playbooks/kms-stage.yaml"
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --syntax-check "$(SCOPE)/ansible/playbooks/kms-acme-tools.yaml"
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --syntax-check "$(SCOPE)/ansible/playbooks/nut-install.yaml"
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --syntax-check "$(SCOPE)/ansible/playbooks/verify-nut.yaml"

bootstrap verify harden verify-hardening diff apply nut-install verify-nut: check-tools ssh-key-check
	@case "$$HOST" in ups-aux|ups-pi|ups-metal) ;; \
	  *) printf '%s\n' 'Set HOST to exactly ups-aux, ups-pi, or ups-metal.' >&2; exit 2;; esac; \
	case "$$ASK_BECOME_PASS" in ''|0) set -- ;; \
	  1) test "$@" = bootstrap || { printf '%s\n' 'ASK_BECOME_PASS is only for bootstrap.' >&2; exit 2; }; set -- --ask-become-pass ;; \
	  *) printf '%s\n' 'ASK_BECOME_PASS must be 0 or 1.' >&2; exit 2;; esac; \
	case "$@" in \
	  nut-install|verify-nut) \
	    test "$$HOST" = ups-aux || { echo 'NUT monitoring requires HOST=ups-aux.' >&2; exit 2; }; \
	    set -- "$(SCOPE)/ansible/playbooks/$@.yaml" ;; \
	  diff|apply) \
	    set -- "$$@" --diff "$(SCOPE)/ansible/playbooks/bootstrap.yaml" "$(SCOPE)/ansible/playbooks/harden.yaml"; \
	    if [ "$@" = diff ]; then set -- --check "$$@"; fi ;; \
	  *) set -- "$$@" "$(SCOPE)/ansible/playbooks/$@.yaml" ;; \
	esac; \
	exec "$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --limit "$$HOST" "$$@"

# Use the shared workstation environment; no secret values enter Make or Ansible.
.PHONY: password-create password-reveal password-apply
password-create password-reveal password-apply:
	@case "$$HOST" in ups-aux|ups-pi|ups-metal) ;; \
	  *) printf '%s\n' 'Set HOST to exactly ups-aux, ups-pi, or ups-metal.' >&2; exit 2;; esac; \
	exec "$(HOMELAB_PYTHON)" -I -B \
	  "$(SCOPE)/../../scripts/coordinator_password_cli.py" $(patsubst password-%,%,$@) --host "$$HOST"

.PHONY: ssh-key-create ssh-key-load ssh-key-public ssh-key-unload ssh-key-check
ssh-key-create ssh-key-load ssh-key-public:
	@"$(HOMELAB_PYTHON)" -I -B \
	  "$(SCOPE)/../../scripts/coordinator_ssh_cli.py" $(patsubst ssh-key-%,%,$@)

ssh-key-check ssh-key-unload: check-tools
	@"$(PYTHON)" -I -B "$(SCOPE)/../../scripts/coordinator_ssh_cli.py" $(patsubst ssh-key-%,%,$@)

password-apply: ssh-key-check

.PHONY: cert-ttl
ifeq ($(HOST),ups-aux)
cert-ttl: ssh-key-check
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/cert_ttl.py" ups-aux
else
cert-ttl:
	@case "$$HOST" in ups-pi|ups-metal) echo "No certificate inventory configured for $$HOST yet." >&2 ;; \
	  *) echo 'Set HOST to exactly ups-aux, ups-pi, or ups-metal.' >&2 ;; esac
	@exit 2
endif

.PHONY: kms-stage
kms-stage: check-tools ssh-key-check
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust KMS staging.' >&2; exit 2; }
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --limit ups-aux --diff "$(SCOPE)/ansible/playbooks/kms-stage.yaml"

.PHONY: kms-acme-tools
kms-acme-tools: check-tools ssh-key-check
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust ACME.' >&2; exit 2; }
	@"$(ANSIBLE_PLAYBOOK)" -i "$(SCOPE)/inventory.yaml" --limit ups-aux --diff "$(SCOPE)/ansible/playbooks/kms-acme-tools.yaml"

# Staging is the default; production always requires explicit selection.
ACME_ENVIRONMENT ?= staging
ACME_STATE_MODE ?= recover
# Public path only; ciphertext is read by the Python helper.
export ACME_IMPORT_RECORD
.PHONY: kms-acme-state
kms-acme-state: ssh-key-check
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust ACME.' >&2; exit 2; }
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/trust_kms_acme_state_operator.py" \
	  --environment "$(ACME_ENVIRONMENT)" --mode "$(ACME_STATE_MODE)" --email "$$ACME_EMAIL" \
	  --wrap "$(HOMELAB_VENV)/bin/homelab-wrap" --unwrap "$(HOMELAB_VENV)/bin/homelab-unwrap"

.PHONY: kms-tls-authorize kms-tls-status kms-tls-check kms-restart
kms-tls-authorize: ssh-key-check
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust TLS.' >&2; exit 2; }
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/trust_kms_acme_state_operator.py" \
	  --environment production --mode recover --activate-tls --email "$$ACME_EMAIL" \
	  --wrap "$(HOMELAB_VENV)/bin/homelab-wrap" --unwrap "$(HOMELAB_VENV)/bin/homelab-unwrap"

.PHONY: kms-renewal-status kms-renewal-stop kms-renewal-smoke kms-renewal-check
kms-renewal-status kms-renewal-stop kms-renewal-smoke kms-renewal-check: ssh-key-check
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust renewal.' >&2; exit 2; }
	@/usr/bin/ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes \
	  -o ForwardAgent=no -i "$(SCOPE)/coordinator_ed25519.pub" administrator@ups-aux.k8s-aux.lundmark.internal \
	  sudo -n $(if $(filter kms-renewal-check,$@),/usr/bin/systemctl --wait start trust-kms-renew.service,/usr/local/sbin/trust-kms-renew $(patsubst kms-renewal-%,%,$@))

kms-tls-status: ssh-key-check
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust TLS.' >&2; exit 2; }
	@/usr/bin/ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes \
	  -o ForwardAgent=no -i "$(SCOPE)/coordinator_ed25519.pub" administrator@ups-aux.k8s-aux.lundmark.internal \
	  sudo -n /usr/local/sbin/trust-kms-tls status

.PHONY: kms-acme-status
kms-acme-status: ssh-key-check
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust TLS.' >&2; exit 2; }
	@/usr/bin/ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes \
	  -o ForwardAgent=no -i "$(SCOPE)/coordinator_ed25519.pub" administrator@ups-aux.k8s-aux.lundmark.internal \
	  sudo -n /usr/local/sbin/trust-kms-acme-record status production

kms-tls-check:
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust TLS.' >&2; exit 2; }
	@"$(KMS_PYTHON)" -I -B "$(SCOPE)/../../scripts/trust_kms_tls_check.py"

kms-restart: ssh-key-check
	@test "$$HOST" = ups-aux || { printf '%s\n' 'Set HOST to ups-aux for Trust KMS restart.' >&2; exit 2; }
	@/usr/bin/ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes \
	  -o ForwardAgent=no -i "$(SCOPE)/coordinator_ed25519.pub" administrator@ups-aux.k8s-aux.lundmark.internal \
	  sudo -n /usr/bin/systemctl restart trust-kms.service
