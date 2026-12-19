.PHONY: zfs-key-enroll zfs-key-verify zfs-key-install zfs-status
zfs-key-enroll: private ZFS_WRAP_OPTION := --wrap "$(HOMELAB_VENV)/bin/homelab-wrap"
zfs-key-enroll zfs-key-verify:
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/zfs_key.py" \
	  $(patsubst zfs-key-%,%,$@) --scope "$(notdir $(SCOPE))" \
	  $(ZFS_WRAP_OPTION) --unwrap "$(HOMELAB_VENV)/bin/homelab-unwrap"

zfs-key-install: check-tools
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/zfs_key_install.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)" \
	  --kubectl "$(SCOPE)/bin/kubectl" \
	  --unwrap "$(HOMELAB_VENV)/bin/homelab-unwrap"

zfs-status: check-tools
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/../../scripts/zfs_status.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)"
