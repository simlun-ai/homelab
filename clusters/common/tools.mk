CLUSTER_TOOLING = $(PYTHON) -I -B "$(SCOPE)/../common/tooling.py"

.PHONY: tools install-admin-shell check-admin-shell check-talosctl check-kubectl
tools: install-admin-shell
	@$(CLUSTER_TOOLING) install --tool talosctl --tool kubectl --scope "$(SCOPE)"

install-admin-shell:
	@$(CLUSTER_TOOLING) install --tool admin-shell --scope "$(SCOPE)"

# Each cluster selects its check-tools prerequisites. Keep client output pipeable.
check-admin-shell check-talosctl check-kubectl:
	@$(CLUSTER_TOOLING) check --tool $(patsubst check-%,%,$@) --scope "$(SCOPE)" >&2
