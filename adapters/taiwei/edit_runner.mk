.PHONY: agenticeco-taiwei-edit

# This fragment is intentionally loaded after TaiWei-Pin-3D/Makefile.  The
# native Makefile resolves DESIGN_CONFIG and exports the pinned platform,
# Liberty, RC, and OpenROAD settings; this target only launches the isolated
# AgenticECO transaction and never invokes a clean or public flow target.
agenticeco-taiwei-edit:
	@mkdir -p "$(M0_RUN_DIR)"
	@cd "$(M0_RUN_DIR)" && \
	  "$(OPENROAD_EXE)" -no_init -threads "$(NUM_CORES)" -exit "$(M0_TCL)"
