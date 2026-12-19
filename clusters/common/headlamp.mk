.PHONY: headlamp-login-token
headlamp-login-token: check-talosctl check-kubectl
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/headlamp.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)"
