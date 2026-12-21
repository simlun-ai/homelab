.PHONY: admin-session
admin-session: check-admin-shell check-talosctl check-kubectl
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/admin_session.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)"
