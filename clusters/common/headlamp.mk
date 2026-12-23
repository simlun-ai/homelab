.PHONY: headlamp-login-token
headlamp-login-token: check-talosctl check-kubectl
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/login_token.py" \
	  --service headlamp --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)"
