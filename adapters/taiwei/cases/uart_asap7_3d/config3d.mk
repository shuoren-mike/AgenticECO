export DESIGN_NICKNAME = uart
export DESIGN_NAME = uart
export PLATFORM = asap7_3D

export CORE_MARGIN = 0.2
export ASPECT_RATIO = 1.0
export CORE_UTILIZATION ?= 45
export PLACE_DENSITY_LB_ADDON = 0.05
export TNS_END_PERCENT = 100
export SKIP_GATE_CLONING = 1
export GLOBAL_ROUTE_ARGS = -verbose -congestion_iterations 30
export DETAILED_ROUTE_END_ITERATION = 16
export NUM_CORES ?= 8

# This is capacity geometry, not a relaxation of the public rule.
export HBT_CUT_WIDTH_UM = 0.032
export HBT_CUT_SPACING_UM = 1.568
export HBT_SITE_PITCH_UM = 1.600
export HBT_SITE_DENSITY ?= 0.18
# The first balanced UART run conservatively reuses the exercised 72/62
# capacity envelope.  These are topology references, never claimed as UART
# observations; the completed 3D DEF remains the source of truth.
export HBT_REFERENCE_PHYSICAL_VIAS ?= 72
export HBT_REFERENCE_LOGICAL_CUTS ?= 62
export HBT_CAPACITY_RESERVE ?= 1.05
export HBT_CAPACITY_EXTRA ?= 0

export AGENTICECO_IO_MIN_DISTANCE_UM ?= 1.600

export SC_LEF_UPPER_COVER ?= \
  $(PLATFORM_DIR)/lef_bottom/asap7sc7p5t_28_R_1x_220121a.bottom.lef \
  $(PLATFORM_DIR)/lef_upper/asap7sc7p5t_28_R_1x_220121a.upper.cover.lef
export SC_LEF_BOTTOM_COVER ?= \
  $(PLATFORM_DIR)/lef_bottom/asap7sc7p5t_28_R_1x_220121a.bottom.cover.lef \
  $(PLATFORM_DIR)/lef_upper/asap7sc7p5t_28_R_1x_220121a.upper.lef
export MACRO_PLACE_HALO_UPPER ?= 1 1
export MACRO_PLACE_HALO_BOTTOM ?= 1 1
