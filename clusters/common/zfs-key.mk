.PHONY: zfs-key-enroll zfs-key-verify
zfs-key-enroll: private ZFS_WRAP_OPTION := --wrap "$(HSM_VENV)/bin/homelab-wrap"
zfs-key-enroll zfs-key-verify:
	@"$(HSM_VENV)/bin/python" -I -B "$(SCOPE)/../../scripts/zfs_key.py" \
	  $(patsubst zfs-key-%,%,$@) --scope "$(notdir $(SCOPE))" \
	  $(ZFS_WRAP_OPTION) --unwrap "$(HSM_VENV)/bin/homelab-unwrap"
