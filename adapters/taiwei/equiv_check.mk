.PHONY: agenticeco-taiwei-equiv-check-export

# Loaded after TaiWei-Pin-3D/Makefile so that LIB_FILES is the exact unified
# bottom+upper processed-Liberty set for the selected 3D platform.
agenticeco-taiwei-equiv-check-export:
	@mkdir -p "$(M05_RUN_DIR)"
	@cd "$(M05_RUN_DIR)" && \
	  "$(OPENROAD_EXE)" -no_init -threads "$(NUM_CORES)" -exit "$(M05_TCL)"
