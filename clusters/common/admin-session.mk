.PHONY: admin-session install-admin-shell check-admin-shell
tools: install-admin-shell
check-tools: check-admin-shell

install-admin-shell check-admin-shell:
	@$(PYTHON) -I -B "$(SCOPE)/../common/tooling.py" $(patsubst %-admin-shell,%,$@) --tool admin-shell --scope "$(SCOPE)"

admin-session: check-admin-shell check-talosctl check-kubectl
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/admin_session.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)"
