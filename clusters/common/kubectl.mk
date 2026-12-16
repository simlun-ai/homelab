.PHONY: kubectl check-talosctl check-kubectl
check-talosctl check-kubectl:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" check --tool $(patsubst check-%,%,$@) --scope "$(SCOPE)" >&2

# Preserve literal dollar signs in JSONPath, Go templates and exec arguments.
kubectl: override export KUBECTL_ARGS := $(value KUBECTL_ARGS)
kubectl: check-talosctl check-kubectl
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/cluster_clients.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)"
