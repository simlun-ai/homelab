.PHONY: cert-ttl
ifneq ($(filter trust backup,$(notdir $(SCOPE))),)
cert-ttl: check-talosctl check-kubectl
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/cert_ttl.py" \
	  "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)"
else
cert-ttl:
	@echo "No certificate inventory configured for $(notdir $(SCOPE)) yet." >&2
	@exit 2
endif
