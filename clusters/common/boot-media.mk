override SCHEMATIC_TOOL = $(PYTHON) -I -B "$(SCOPE)/../common/schematic.py"
export SCHEMATIC DEVICE

.PHONY: schematic-id installer-image iso iso-write
schematic-id:
	@test -n "$$SCHEMATIC" || { echo 'Set SCHEMATIC to a public YAML file (relative to clusters/$(notdir $(SCOPE)) or absolute).' >&2; exit 2; }
	@$(SCHEMATIC_TOOL) -- "$$SCHEMATIC"

installer-image: schematic-id
	@$(SCHEMATIC_TOOL) --installer-image \
	  --arch $(BOOT_ARCH) --scope "$(SCOPE)" -- "$$SCHEMATIC"

iso:
	@$(SCHEMATIC_TOOL) --iso \
	  --arch $(BOOT_ARCH) --scope "$(SCOPE)" -- "$(ISO_SCHEMATIC)"

iso-write:
	@test -n "$$DEVICE" || { echo 'Set DEVICE to the whole USB disk to overwrite.' >&2; exit 2; }
	@$(SCHEMATIC_TOOL) --write-iso="$$DEVICE" \
	  --arch $(BOOT_ARCH) --scope "$(SCOPE)" -- "$(ISO_SCHEMATIC)"
