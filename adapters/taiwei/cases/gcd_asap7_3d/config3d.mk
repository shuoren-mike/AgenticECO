export DESIGN_NAME = gcd
export PLATFORM    = asap7_3D

export PLACE_DENSITY_LB_ADDON = 0.10
export TNS_END_PERCENT        = 100
export SKIP_GATE_CLONING   = 1
export CORE_MARGIN = 0.2
export GLOBAL_ROUTE_ARGS = -verbose -congestion_iterations 30
export DETAILED_ROUTE_END_ITERATION = 5
export CORE_UTILIZATION ?= 60

# AgenticECO FLOW_VARIANT=hbt_capacity_drt5.  These knobs describe capacity;
# they do not relax the ASAP7 hb_layer rule (0.032 + 1.568 = 1.600 um pitch).
export HBT_CUT_WIDTH_UM = 0.032
export HBT_CUT_SPACING_UM = 1.568
export HBT_SITE_PITCH_UM = 1.600
export HBT_SITE_DENSITY = 0.5
export HBT_OBSERVED_PHYSICAL_VIAS = 72
export HBT_OBSERVED_LOGICAL_CUTS = 62
export HBT_CAPACITY_RESERVE = 1.05
export HBT_CAPACITY_EXTRA = 0

export NUM_CORES   ?= 32

export SC_LEF_UPPER_COVER ?= \
  $(PLATFORM_DIR)/lef_bottom/asap7sc7p5t_28_R_1x_220121a.bottom.lef \
  $(PLATFORM_DIR)/lef_upper/asap7sc7p5t_28_R_1x_220121a.upper.cover.lef
export SC_LEF_BOTTOM_COVER ?= \
  $(PLATFORM_DIR)/lef_bottom/asap7sc7p5t_28_R_1x_220121a.bottom.cover.lef \
  $(PLATFORM_DIR)/lef_upper/asap7sc7p5t_28_R_1x_220121a.upper.lef
export MACRO_PLACE_HALO_UPPER ?= 1 1
export MACRO_PLACE_HALO_BOTTOM ?= 1 1
