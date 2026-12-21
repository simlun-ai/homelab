.PHONY: kubectl
# Preserve literal dollar signs in JSONPath, Go templates and exec arguments.
kubectl: override export KUBECTL_ARGS := $(value KUBECTL_ARGS)
kubectl: check-talosctl check-kubectl
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/cluster_clients.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)"
