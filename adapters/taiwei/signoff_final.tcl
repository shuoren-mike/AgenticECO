# AgenticECO TaiWei signoff: DEF-load OpenRCX/STA/power process.

proc m1_require {name} {
  if {![info exists ::env($name)] || $::env($name) eq ""} {
    error "missing required environment variable $name"
  }
  return $::env($name)
}

proc m1_put {fh key value} {
  regsub -all {[\t\r\n]} $value { } value
  puts $fh "$key\t$value"
}

set input_def [m1_require M1_ROUTED_DEF]
set input_sdc [m1_require M1_ROUTED_SDC]
set final_dir [m1_require M1_FINAL_DIR]
set drc_report [m1_require M1_DRC_REPORT]

source $::env(OPENROAD_SCRIPTS_DIR)/load.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/util.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/final_util.tcl
load_design $input_def $input_sdc "AgenticECO signoff DEF load"
source $::env(OPENROAD_SCRIPTS_DIR)/placement_utils.tcl

if {[llength [all_clocks]] == 0} {
  error "routed SDC created no clocks"
}
set_propagated_clock [all_clocks]
global_connect

set extraction_start [clock milliseconds]
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file $::env(RCX_RULES)
set extraction_elapsed [expr {([clock milliseconds] - $extraction_start) / 1000.0}]
set spef [file join $final_dir extracted.spef]
write_spef $spef
read_spef $spef

_configure_openroad_power_activity_for_eval
set power_report [file join $final_dir power.rpt]
report_power -digits 9 > $power_report
set timing_report [file join $final_dir timing.rpt]
report_checks -path_delay max -fields {slew cap input_pins} -format full_clock_expanded -digits 6 > $timing_report
set min_timing_report [file join $final_dir timing_min.rpt]
report_checks -path_delay min -fields {slew cap input_pins} -format full_clock_expanded -digits 6 > $min_timing_report

set violations [_count_route_drc_violations $drc_report]
set hbt_count [_count_hb_vias_from_openroad_db]
set metrics [open [file join $final_dir final_metrics.tsv] {WRONLY CREAT EXCL}]
m1_put $metrics phase def_reload_openrcx_signoff
m1_put $metrics extraction_seconds $extraction_elapsed
m1_put $metrics wns_max [sta::worst_slack -max]
m1_put $metrics tns_max [sta::total_negative_slack -max]
m1_put $metrics failing_endpoints_max [sta::endpoint_violation_count max]
m1_put $metrics wns_min [sta::worst_slack -min]
m1_put $metrics tns_min [sta::total_negative_slack -min]
m1_put $metrics failing_endpoints_min [sta::endpoint_violation_count min]
m1_put $metrics drc_violations $violations
m1_put $metrics hbt_physical_vias $hbt_count
m1_put $metrics power_report $power_report
m1_put $metrics spef $spef
close $metrics

report_wire_length -net {*} -detailed_route -file [file join $final_dir wire_length.rpt]
write_db [file join $final_dir final.odb]
write_def [file join $final_dir final.def]
puts "AGENTICECO_M1_FINAL_DONE wns=[sta::worst_slack -max] tns=[sta::total_negative_slack -max] drc=$violations hbt=$hbt_count"
exit
