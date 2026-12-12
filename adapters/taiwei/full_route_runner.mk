.PHONY: agenticeco-taiwei-full-route agenticeco-taiwei-signoff-final

# Loaded after TaiWei-Pin-3D/Makefile so the pinned platform and Liberty/RC
# environment is identical to the public flow.  Both targets work only in a
# fresh AgenticECO run directory.
agenticeco-taiwei-full-route:
	@mkdir -p "$(M1_ROUTE_DIR)"
	@cd "$(M1_ROUTE_DIR)" && \
	  "$(OPENROAD_EXE)" -no_init -threads "$(NUM_CORES)" -exit "$(M1_ROUTE_TCL)"

agenticeco-taiwei-signoff-final:
	@mkdir -p "$(M1_FINAL_DIR)"
	@cd "$(M1_FINAL_DIR)" && \
	  "$(OPENROAD_EXE)" -no_init -threads "$(NUM_CORES)" -exit "$(M1_FINAL_TCL)"
