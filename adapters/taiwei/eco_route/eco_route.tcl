# AgenticECO eco_route: minimal-disturbance ECO routing pass.
# Input DEF encodes the ring contract textually: frozen world = FIXED
# wiring (pinned DRT never rips FIXED nets, skips them at write-back, and
# suppresses ALL-ripup iterations), reroute set = unrouted nets.  GRT in
# the pinned build only builds guides for unrouted nets, so the pass is
# incremental by construction.  Stock OpenROAD commands only; the engine
# is never patched.

proc ecor_require {name} {
  if {![info exists ::env($name)] || $::env($name) eq ""} {
    error "missing required environment variable $name"
  }
  return $::env($name)
}

proc ecor_put {fh key value} {
  regsub -all {[\t\r\n]} $value { } value
  puts $fh "$key\t$value"
}

set input_def [ecor_require ECOR_INPUT_DEF]
set input_sdc [ecor_require ECOR_INPUT_SDC]
set route_dir [ecor_require ECOR_ROUTE_DIR]

source $::env(OPENROAD_SCRIPTS_DIR)/load.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/util.tcl
load_design $input_def $input_sdc "AgenticECO eco_route load"
source $::env(OPENROAD_SCRIPTS_DIR)/placement_utils.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/final_util.tcl

if {[llength [all_clocks]] == 0} {
  error "input SDC created no clocks"
}
set_propagated_clock [all_clocks]
global_connect

# Wiring census as the router will see it: per-path wire type from the
# encoded wire (dbNet-level flags are not populated by the DEF reader).
set n_routed 0
set n_fixed 0
set n_unrouted 0
set unrouted_names {}
set decoder [odb::new_dbWireDecoder]
foreach net [[ord::get_db_block] getNets] {
  if {[$net isSpecial]} { continue }
  set sig [$net getSigType]
  if {$sig eq "POWER" || $sig eq "GROUND"} { continue }
  set wire [$net getWire]
  if {$wire eq "NULL"} {
    incr n_unrouted
    lappend unrouted_names [$net getName]
    continue
  }
  $decoder begin $wire
  $decoder next
  if {[$decoder getWireType] eq "FIXED"} { incr n_fixed } else { incr n_routed }
}
odb::delete_dbWireDecoder $decoder
puts "AGENTICECO_ECOR_NET_STATUS routed=$n_routed fixed=$n_fixed unrouted=$n_unrouted"
puts "AGENTICECO_ECOR_REROUTE_SET $unrouted_names"
if {$n_unrouted == 0} {
  error "eco_route input has no unrouted nets: nothing to do"
}

set grt_start [clock milliseconds]
global_route -congestion_report_file [file join $route_dir congestion.rpt]
set grt_elapsed [expr {([clock milliseconds] - $grt_start) / 1000.0}]
if {![grt::have_routes]} {
  error "global route made no guides for the reroute set"
}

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
puts "AGENTICECO_ECOR_DRT_ARGS $drt_args"
set drt_start [clock milliseconds]
detailed_route {*}$drt_args
set drt_elapsed [expr {([clock milliseconds] - $drt_start) / 1000.0}]

set drvs [detailed_route_num_drvs]
set routed [design_is_routed]
set violations [_count_route_drc_violations $drc_report]

set metrics [open [file join $route_dir route_metrics.tsv] {WRONLY CREAT EXCL}]
ecor_put $metrics phase eco_route
ecor_put $metrics input_def $input_def
ecor_put $metrics nets_routed_status $n_routed
ecor_put $metrics nets_fixed_status $n_fixed
ecor_put $metrics nets_unrouted_status $n_unrouted
ecor_put $metrics reroute_set $unrouted_names
ecor_put $metrics global_route_seconds $grt_elapsed
ecor_put $metrics pin_access_seconds $pa_elapsed
ecor_put $metrics detailed_route_seconds $drt_elapsed
ecor_put $metrics detailed_route_drvs $drvs
ecor_put $metrics drc_violations $violations
ecor_put $metrics design_is_routed $routed
ecor_put $metrics drc_report $drc_report
close $metrics

write_db [file join $route_dir routed.odb]
write_def [file join $route_dir routed.def]

if {!$routed} {
  error "eco_route DRT left unrouted nets"
}
puts "AGENTICECO_ECOR_ROUTE_DONE drvs=$drvs drc=$violations grt_s=$grt_elapsed drt_s=$drt_elapsed"
exit
