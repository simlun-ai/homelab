.PHONY: secrets-init
secrets-init: check-tools
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/talos_secrets_init.py" \
	  --scope "$(notdir $(SCOPE))"
