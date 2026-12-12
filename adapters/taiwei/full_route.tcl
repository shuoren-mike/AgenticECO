# AgenticECO TaiWei: full detailed-route rerun from an immutable routed ODB.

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

set input_odb [m1_require M1_INPUT_ODB]
set input_sdc [m1_require M1_INPUT_SDC]
set route_dir [m1_require M1_ROUTE_DIR]

source $::env(OPENROAD_SCRIPTS_DIR)/load.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/util.tcl
load_design $input_odb $input_sdc "AgenticECO full-route load"
source $::env(OPENROAD_SCRIPTS_DIR)/placement_utils.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/final_util.tcl

if {[llength [all_clocks]] == 0} {
  error "input SDC created no clocks"
}
if {![grt::have_routes]} {
  error "input ODB has no global-route guides"
}
set_propagated_clock [all_clocks]

set pa_start [clock milliseconds]
pin_access
set pa_elapsed [expr {([clock milliseconds] - $pa_start) / 1000.0}]

set drc_report [file join $route_dir route_drc.rpt]
set maze_report [file join $route_dir maze.log]
set drt_args [list \
  -output_drc $drc_report \
  -output_maze $maze_report \
  -db_process_node 1 \
  -or_k 1.0 \
  -droute_end_iter $::env(DETAILED_ROUTE_END_ITERATION) \
  -verbose 1 \
  -no_pin_access \
  -drc_report_iter_step 5]
puts "AGENTICECO_M1_DRT_ARGS $drt_args"
set drt_start [clock milliseconds]
detailed_route {*}$drt_args
set drt_elapsed [expr {([clock milliseconds] - $drt_start) / 1000.0}]

set drvs [detailed_route_num_drvs]
set routed [design_is_routed]
set violations [_count_route_drc_violations $drc_report]

set metrics [open [file join $route_dir route_metrics.tsv] {WRONLY CREAT EXCL}]
m1_put $metrics phase full_detailed_route
m1_put $metrics input_odb $input_odb
m1_put $metrics pin_access_seconds $pa_elapsed
m1_put $metrics detailed_route_seconds $drt_elapsed
m1_put $metrics detailed_route_drvs $drvs
m1_put $metrics drc_violations $violations
m1_put $metrics design_is_routed $routed
m1_put $metrics drc_report $drc_report
close $metrics

report_wire_length -net {*} -detailed_route -file [file join $route_dir route_wire_length.rpt]
write_db [file join $route_dir routed.odb]
write_def [file join $route_dir routed.def]
write_verilog [file join $route_dir routed.v]
write_sdc [file join $route_dir routed.sdc]

if {!$routed} {
  error "full DRT left unrouted nets"
}
puts "AGENTICECO_M1_ROUTE_DONE drvs=$drvs drc=$violations elapsed_s=$drt_elapsed"
exit
