TOFU_INFRA_SCOPE ?= infrastructure

.PHONY: tofu-tools tofu-check tofu-key-enroll tofu-key-verify tofu-validate tofu-plan tofu-apply tofu-state-recover
tofu-tools:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" install --tool tofu --scope "$(SCOPE)"

tofu-check:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" check --tool tofu --scope "$(SCOPE)"

tofu-key-enroll tofu-key-verify:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/tofu_key.py" \
	  $(patsubst tofu-key-%,%,$@) --scope "$(TOFU_INFRA_SCOPE)"

tofu-plan tofu-apply: check-tools
tofu-validate tofu-plan tofu-apply: tofu-check
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/tofu.py" \
	  $(patsubst tofu-%,%,$@) --scope "$(TOFU_INFRA_SCOPE)" --ram-root "$(RAM_ROOT)"

export TOFU_RECOVERY_FILE
tofu-state-recover: tofu-check
	@test -n "$$TOFU_RECOVERY_FILE" || { echo 'Set TOFU_RECOVERY_FILE to the retained RAM recovery file.' >&2; exit 2; }
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/tofu.py" \
	  state-recover --scope "$(TOFU_INFRA_SCOPE)" --ram-root "$(RAM_ROOT)" --recovery-file "$$TOFU_RECOVERY_FILE"

TOFU_PUBLISH_TARGETS := tofu-state-publish
tofu-state-publish: PUBLISH_SCOPE := $(TOFU_INFRA_SCOPE)
ifdef TOFU_WORKLOAD_SCOPE
TOFU_PUBLISH_TARGETS += tofu-workload-state-publish
tofu-workload-state-publish: PUBLISH_SCOPE := $(TOFU_WORKLOAD_SCOPE)
endif

.PHONY: $(TOFU_PUBLISH_TARGETS)
# Preserve literal Make and shell syntax in the operator's message.
$(TOFU_PUBLISH_TARGETS): override export MESSAGE := $(value MESSAGE)
$(TOFU_PUBLISH_TARGETS):
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/tofu_publish.py" --scope "$(PUBLISH_SCOPE)"
