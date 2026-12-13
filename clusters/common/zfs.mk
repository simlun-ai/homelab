.PHONY: zfs-key-enroll zfs-key-verify zfs-key-install zfs-status
zfs-key-enroll: private ZFS_WRAP_OPTION := --wrap "$(HSM_VENV)/bin/homelab-wrap"
zfs-key-enroll zfs-key-verify:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/zfs_key.py" \
	  $(patsubst zfs-key-%,%,$@) --scope "$(notdir $(SCOPE))" \
	  $(ZFS_WRAP_OPTION) --unwrap "$(HSM_VENV)/bin/homelab-unwrap"

zfs-key-install: check-tools
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/zfs_key_install.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)" \
	  --talosctl "$(SCOPE)/bin/talosctl" --kubectl "$(SCOPE)/bin/kubectl" \
	  --unwrap "$(HSM_VENV)/bin/homelab-unwrap"

zfs-status: check-tools
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/zfs_status.py" \
	  --scope "$(notdir $(SCOPE))" --ram-root "$(RAM_ROOT)" \
	  --unwrap "$(HSM_VENV)/bin/homelab-unwrap"
