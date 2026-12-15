override TOFU_CLUSTER := $(notdir $(SCOPE))

.PHONY: tofu-tools tofu-check
tofu-tools:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" install --tool tofu --scope "$(SCOPE)"

tofu-check:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" check --tool tofu --scope "$(SCOPE)"

export TOFU_RECOVERY_FILE
TOFU_ACTIONS := key-enroll key-verify validate plan apply state-recover state-publish
TOFU_INFRA_TARGETS := $(addprefix tofu-,$(TOFU_ACTIONS))
TOFU_WORKLOAD_TARGETS := $(addprefix tofu-workload-,$(TOFU_ACTIONS))
.PHONY: $(TOFU_INFRA_TARGETS) $(TOFU_WORKLOAD_TARGETS)
$(TOFU_INFRA_TARGETS): override STATE_SCOPE := $(TOFU_CLUSTER)/infrastructure
$(TOFU_WORKLOAD_TARGETS): override STATE_SCOPE := $(TOFU_CLUSTER)/workload

tofu-key-enroll tofu-key-verify tofu-workload-key-enroll tofu-workload-key-verify:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/tofu_key.py" \
	  $(lastword $(subst -, ,$@)) --scope "$(STATE_SCOPE)"

tofu-plan tofu-apply tofu-workload-plan tofu-workload-apply: check-tools
tofu-validate tofu-plan tofu-apply tofu-workload-validate tofu-workload-plan tofu-workload-apply: tofu-check
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/tofu.py" \
	  $(lastword $(subst -, ,$@)) --scope "$(STATE_SCOPE)" --ram-root "$(RAM_ROOT)"

tofu-state-recover tofu-workload-state-recover: tofu-check
	@test -n "$$TOFU_RECOVERY_FILE" || { echo 'Set TOFU_RECOVERY_FILE to the retained RAM recovery file.' >&2; exit 2; }
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/tofu.py" \
	  state-recover --scope "$(STATE_SCOPE)" --ram-root "$(RAM_ROOT)" --recovery-file "$$TOFU_RECOVERY_FILE"

# Preserve literal Make and shell syntax in the operator's message.
tofu-state-publish tofu-workload-state-publish: override export MESSAGE := $(value MESSAGE)
tofu-state-publish tofu-workload-state-publish:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/tofu_publish.py" --scope "$(STATE_SCOPE)"
