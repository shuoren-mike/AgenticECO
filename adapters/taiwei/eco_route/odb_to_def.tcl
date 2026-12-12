# AgenticECO eco_route helper: serialize a post-edit ODB checkpoint to DEF
# so the textual ring contract (FIXED flip / wiring strip) can be applied.

proc ecor_require {name} {
  if {![info exists ::env($name)] || $::env($name) eq ""} {
    error "missing required environment variable $name"
  }
  return $::env($name)
}

set input_odb [ecor_require ECOR_INPUT_ODB]
set input_sdc [ecor_require ECOR_INPUT_SDC]
set out_def [ecor_require ECOR_OUT_DEF]

source $::env(OPENROAD_SCRIPTS_DIR)/load.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/util.tcl
load_design $input_odb $input_sdc "AgenticECO eco_route odb2def"

write_def $out_def
puts "AGENTICECO_ECOR_ODB2DEF_DONE $out_def"
exit
