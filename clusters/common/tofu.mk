TOFU_INFRA_SCOPE ?= infrastructure

.PHONY: tofu-tools tofu-check tofu-key-enroll tofu-key-verify tofu-validate tofu-plan tofu-apply tofu-state-recover
tofu-tools:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" install --tool tofu --scope "$(SCOPE)"

tofu-check:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" check --tool tofu --scope "$(SCOPE)"

tofu-key-enroll tofu-key-verify:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_tofu_key.py" \
	  $(patsubst tofu-key-%,%,$@) --scope "$(TOFU_INFRA_SCOPE)"

tofu-plan tofu-apply: check-tools
tofu-validate tofu-plan tofu-apply: tofu-check
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_tofu.py" \
	  $(patsubst tofu-%,%,$@) --scope "$(TOFU_INFRA_SCOPE)" --ram-root "$(RAM_ROOT)"

export TOFU_RECOVERY_FILE
tofu-state-recover: tofu-check
	@test -n "$$TOFU_RECOVERY_FILE" || { echo 'Set TOFU_RECOVERY_FILE to the retained RAM recovery file.' >&2; exit 2; }
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/trust_tofu.py" \
	  state-recover --scope "$(TOFU_INFRA_SCOPE)" --ram-root "$(RAM_ROOT)" --recovery-file "$$TOFU_RECOVERY_FILE"
