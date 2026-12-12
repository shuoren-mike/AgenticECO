.PHONY: agenticeco-taiwei-ecoroute agenticeco-taiwei-ecoroute-odb2def

# Loaded after TaiWei-Pin-3D/Makefile so the pinned platform and Liberty/RC
# environment is identical to the public flow.
agenticeco-taiwei-ecoroute:
	@mkdir -p "$(ECOR_ROUTE_DIR)"
	@cd "$(ECOR_ROUTE_DIR)" && \
	  "$(OPENROAD_EXE)" -no_init -threads "$(NUM_CORES)" -exit "$(ECOR_ROUTE_TCL)"

agenticeco-taiwei-ecoroute-odb2def:
	@mkdir -p "$(ECOR_ODB2DEF_DIR)"
	@cd "$(ECOR_ODB2DEF_DIR)" && \
	  "$(OPENROAD_EXE)" -no_init -threads "$(NUM_CORES)" -exit "$(ECOR_ODB2DEF_TCL)"
