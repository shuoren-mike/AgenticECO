# AgenticECO TaiWei edit runner: one delete-free, copy-on-write OpenROAD transaction.
#
# Required environment is exported by TaiWei-Pin-3D's Makefile plus
# adapters/taiwei/edit_runner.sh.  This script never runs detailed_route and never
# writes into the source checkpoint directory.

proc m0_require_env {name} {
  if {![info exists ::env($name)] || $::env($name) eq ""} {
    error "missing required environment variable $name"
  }
  return $::env($name)
}

proc m0_put {fh key value} {
  # TSV is deliberately simple and lossless for the Python manifest builder.
  regsub -all {[\t\r\n]} $value { } value
  puts $fh "$key\t$value"
}

proc m0_tier_from_master_name {name} {
  if {[string match -nocase "*_upper" $name]} {
    return upper
  }
  if {[string match -nocase "*_bottom" $name] ||
      [string match -nocase "*_lower" $name]} {
    return bottom
  }
  return unknown
}

proc m0_tier_areas {} {
  set block [ord::get_db_block]
  set db [ord::get_db]
  set tech [odb::dbDatabase_getTech $db]
  set dbu [odb::dbTech_getDbUnitsPerMicron $tech]
  set upper 0.0
  set bottom 0.0
  set unknown 0.0
  foreach inst [$block getInsts] {
    set master [$inst getMaster]
    if {$master eq "NULL" || [$master getType] ne "CORE"} {
      continue
    }
    set area [expr {double([$master getWidth]) * double([$master getHeight]) /
                    double($dbu * $dbu)}]
    switch -- [m0_tier_from_master_name [$master getName]] {
      upper { set upper [expr {$upper + $area}] }
      bottom { set bottom [expr {$bottom + $area}] }
      default { set unknown [expr {$unknown + $area}] }
    }
  }
  return [list $upper $bottom $unknown]
}

proc m0_write_inventory {phase} {
  set run_dir [m0_require_env M0_RUN_DIR]
  set path [file join $run_dir "${phase}_cell_inventory.tsv"]
  set db [ord::get_db]
  set tech [odb::dbDatabase_getTech $db]
  set dbu [odb::dbTech_getDbUnitsPerMicron $tech]
  set rows {}
  foreach inst [[ord::get_db_block] getInsts] {
    set master [$inst getMaster]
    set master_name [$master getName]
    set width [expr {double([$master getWidth]) / $dbu}]
    set height [expr {double([$master getHeight]) / $dbu}]
    lassign [$inst getLocation] x y
    lappend rows [list [$inst getName] $master_name \
      [m0_tier_from_master_name $master_name] $width $height \
      [expr {double($x) / $dbu}] [expr {double($y) / $dbu}] \
      [$inst getPlacementStatus]]
  }
  set fh [open $path {WRONLY CREAT EXCL}]
  puts $fh "instance\tmaster\ttier\twidth_um\theight_um\tx_um\ty_um\tplacement_status"
  foreach row [lsort -dictionary -index 0 $rows] {
    puts $fh [join $row "\t"]
  }
  close $fh
  puts "AGENTICECO_M0_INVENTORY $phase $path"
}

proc m0_site_name {master} {
  set site [::odb::dbMaster_getSite $master]
  if {$site eq "" || $site eq "NULL"} {
    return ""
  }
  return [$site getName]
}

proc m0_matches_dont_use {master_name} {
  if {![info exists ::env(DONT_USE_CELLS)]} {
    return 0
  }
  foreach pattern $::env(DONT_USE_CELLS) {
    if {[string match $pattern $master_name]} {
      return 1
    }
  }
  return 0
}

proc m0_parse_equiv_report {path} {
  set cells {}
  set fh [open $path r]
  while {[gets $fh line] >= 0} {
    # Table columns: cell, area, area ratio, leakage, leakage ratio, VT.
    if {[regexp {^\*?(\S+)\s+[-+0-9.eE]+\s+[-+0-9.eE]+\s+[-+0-9.eE]+\s+[-+0-9.eE]+\s+\S+\s*$} \
          $line _ cell_name]} {
      lappend cells $cell_name
    }
  }
  close $fh
  return [lsort -unique $cells]
}

proc m0_instance_has_dont_touch {inst} {
  if {[$inst isDoNotTouch]} {
    return 1
  }
  foreach iterm [$inst getITerms] {
    set net [$iterm getNet]
    if {$net ne "NULL" && [$net isDoNotTouch]} {
      return 1
    }
  }
  return 0
}

proc m0_instance_on_clock {inst clock_net_names} {
  array set clock_lookup {}
  foreach name $clock_net_names {
    set clock_lookup($name) 1
  }
  foreach iterm [$inst getITerms] {
    set mterm [$iterm getMTerm]
    if {[$mterm getSigType] eq "CLOCK"} {
      return 1
    }
    set net [$iterm getNet]
    if {$net ne "NULL" && [info exists clock_lookup([$net getName])]} {
      return 1
    }
  }
  return 0
}

proc m0_write_safe_candidates {} {
  set run_dir [m0_require_env M0_RUN_DIR]
  set report_dir [file join $run_dir equiv_reports]
  file mkdir $report_dir
  array set registers {}
  foreach reg [all_registers -cells] {
    set registers([get_full_name $reg]) 1
  }
  set clock_net_names [_clock_net_name_set $::env(M0_INPUT_SDC)]

  array set equiv_cache {}
  array set safe_actions {}
  set candidate_rows {}
  set rejection_rows {}
  set block [ord::get_db_block]
  set db [ord::get_db]
  set tech [odb::dbDatabase_getTech $db]
  set dbu [odb::dbTech_getDbUnitsPerMicron $tech]

  foreach inst [$block getInsts] {
    set instance_name [$inst getName]
    set master [$inst getMaster]
    set master_name [$master getName]
    set reason ""
    set status [$inst getPlacementStatus]
    if {$status ne "PLACED"} {
      set reason "placement_status_$status"
    } elseif {[$master getType] ne "CORE"} {
      set reason "master_not_CORE"
    } elseif {[m0_site_name $master] eq ""} {
      set reason "master_has_no_site"
    } elseif {[m0_instance_has_dont_touch $inst]} {
      set reason "dont_touch"
    } elseif {[$master isSequential] || [info exists registers($instance_name)]} {
      set reason "register"
    } elseif {[m0_instance_on_clock $inst $clock_net_names]} {
      set reason "clock_connected"
    }
    if {$reason ne ""} {
      lappend rejection_rows [list $instance_name $master_name $reason]
      continue
    }

    if {![info exists equiv_cache($master_name)]} {
      set safe_master [regsub -all {[^A-Za-z0-9._-]} $master_name {_}]
      set report [file join $report_dir "${safe_master}.rpt"]
      sta::redirect_file_begin $report
      set report_code [catch {report_equiv_cells -all $master_name} report_error report_options]
      sta::redirect_file_end
      if {$report_code} {
        return -options $report_options $report_error
      }
      set equiv_cache($master_name) [m0_parse_equiv_report $report]
    }

    set source_tier [m0_tier_from_master_name $master_name]
    set source_site [m0_site_name $master]
    set source_height [$master getHeight]
    set source_width [$master getWidth]
    foreach target_name $equiv_cache($master_name) {
      if {$target_name eq $master_name || [m0_matches_dont_use $target_name]} {
        continue
      }
      set target [_find_master_by_name $target_name]
      if {$target eq "" || [$target getType] ne "CORE"} {
        continue
      }
      if {[m0_tier_from_master_name $target_name] ne $source_tier ||
          $source_tier eq "unknown" ||
          [m0_site_name $target] ne $source_site ||
          [$target getHeight] != $source_height} {
        continue
      }
      set safe_actions("$instance_name|$target_name") 1
      lappend candidate_rows [list $instance_name $master_name $target_name $source_tier \
        [format %.9g [expr {double($source_width) / $dbu}]] \
        [format %.9g [expr {double([$target getWidth]) / $dbu}]] \
        [format %.9g [expr {double([$target getWidth]) / double($source_width)}]] \
        $source_site [format %.9g [expr {double($source_height) / $dbu}]]]
    }
  }

  set candidate_path [file join $run_dir safe_resize_candidates.tsv]
  set fh [open $candidate_path {WRONLY CREAT EXCL}]
  puts $fh "instance\tcurrent_master\ttarget_master\ttier\tcurrent_width_um\ttarget_width_um\twidth_ratio\tsite\theight_um"
  foreach row [lsort -dictionary -index 0 $candidate_rows] {
    puts $fh [join $row "\t"]
  }
  close $fh
  set rejection_path [file join $run_dir candidate_instance_rejections.tsv]
  set fh [open $rejection_path {WRONLY CREAT EXCL}]
  puts $fh "instance\tmaster\treason"
  foreach row [lsort -dictionary -index 0 $rejection_rows] {
    puts $fh [join $row "\t"]
  }
  close $fh
  puts "AGENTICECO_M05_SAFE_CANDIDATES [llength $candidate_rows] $candidate_path"
  return [array get safe_actions]
}

proc m0_structural_snapshot {phase} {
  set run_dir [m0_require_env M0_RUN_DIR]
  set block [ord::get_db_block]
  set instance_count 0
  set net_count 0
  set iterm_count 0
  set bterm_count 0
  set canonical {}
  set masters [dict create]

  foreach inst [$block getInsts] {
    incr instance_count
    set iname [$inst getName]
    dict set masters $iname [[$inst getMaster] getName]
    lappend canonical [list I $iname]
  }
  foreach net [$block getNets] {
    incr net_count
    set nname [$net getName]
    lappend canonical [list N $nname [$net getSigType]]
    foreach iterm [$net getITerms] {
      incr iterm_count
      lappend canonical [list T $nname [[$iterm getInst] getName] [[$iterm getMTerm] getName]]
    }
    foreach bterm [$net getBTerms] {
      incr bterm_count
      lappend canonical [list B $nname [$bterm getName]]
    }
  }
  # Include unconnected BTerms in the BTerm count/signature.
  foreach bterm [$block getBTerms] {
    if {[$bterm getNet] eq "NULL"} {
      incr bterm_count
      lappend canonical [list B NA [$bterm getName]]
    }
  }
  set canonical [lsort -dictionary $canonical]
  set canonical_path [file join $run_dir "${phase}_connectivity.tsv"]
  set fh [open $canonical_path {WRONLY CREAT EXCL}]
  foreach row $canonical {
    puts $fh [join $row "\t"]
  }
  close $fh
  set summary_path [file join $run_dir "${phase}_structure.tsv"]
  set fh [open $summary_path {WRONLY CREAT EXCL}]
  m0_put $fh instances $instance_count
  m0_put $fh nets $net_count
  m0_put $fh iterms $iterm_count
  m0_put $fh bterms $bterm_count
  m0_put $fh connectivity_file $canonical_path
  close $fh
  return [dict create canonical $canonical masters $masters instances $instance_count \
    nets $net_count iterms $iterm_count bterms $bterm_count]
}

proc m0_check_structural_delta {pre post instance_name old_name target_name} {
  set run_dir [m0_require_env M0_RUN_DIR]
  foreach key {instances nets iterms bterms canonical} {
    if {[dict get $pre $key] ne [dict get $post $key]} {
      error "structural signature changed outside sizing master: $key"
    }
  }
  set pre_masters [dict get $pre masters]
  set post_masters [dict get $post masters]
  set diffs {}
  foreach iname [lsort -dictionary [dict keys $pre_masters]] {
    set before [dict get $pre_masters $iname]
    set after [dict get $post_masters $iname]
    if {$before ne $after} {
      lappend diffs [list $iname $before $after]
    }
  }
  set expected [list [list $instance_name $old_name $target_name]]
  if {$diffs ne $expected} {
    error "master-only structural guard failed: expected {$expected}, got {$diffs}"
  }
  set path [file join $run_dir structural_check.tsv]
  set fh [open $path {WRONLY CREAT EXCL}]
  m0_put $fh connectivity_unchanged true
  m0_put $fh counts_unchanged true
  m0_put $fh master_differences [join [lindex $diffs 0] { -> }]
  m0_put $fh proof "only action-manifest master changed"
  close $fh
}

proc m0_write_metrics {phase timing_quality drc_report drc_reason hbt_quality} {
  set run_dir [m0_require_env M0_RUN_DIR]
  set report_path [file join $run_dir "${phase}_metrics.tsv"]
  set power_path [file join $run_dir "${phase}_power.rpt"]
  set cross_path [file join $run_dir "${phase}_cross_tier.rpt"]
  set mixed_path [file join $run_dir "${phase}_mixed_fanout.rpt"]

  set ::env(PIN3D_METRIC_REPORT_MODE) summary
  unset -nocomplain ::env(PIN3D_SKIP_HEAVY_METRIC_REPORTS)
  set cross_stats [extract_cross_tier_net_stats $cross_path]
  set mixed_stats [extract_mixed_fanout_net_stats $mixed_path]
  set hbt_count [_count_hb_vias_from_openroad_db]
  lassign [m0_tier_areas] area_upper area_bottom area_unknown

  report_power > $power_path

  set fh [open $report_path {WRONLY CREAT EXCL}]
  m0_put $fh phase $phase
  m0_put $fh timing_quality $timing_quality
  m0_put $fh wns [sta::worst_slack -max]
  m0_put $fh tns [sta::total_negative_slack -max]
  m0_put $fh failing_endpoints [sta::endpoint_violation_count max]
  m0_put $fh power_report $power_path
  m0_put $fh hbt_physical_vias $hbt_count
  m0_put $fh hbt_physical_vias_quality $hbt_quality
  m0_put $fh cross_tier_nets [dict get $cross_stats cross_tier_all]
  m0_put $fh cross_tier_upper_bottom [dict get $cross_stats upper_bottom]
  m0_put $fh cross_tier_upper_io [dict get $cross_stats upper_io]
  m0_put $fh cross_tier_bottom_io [dict get $cross_stats bottom_io]
  m0_put $fh cross_tier_upper_bottom_io [dict get $cross_stats upper_bottom_io]
  m0_put $fh cross_tier_unknown [dict get $cross_stats unknown]
  m0_put $fh mixed_fanout_nets [dict get $mixed_stats mixed_fanout_all]
  m0_put $fh stdcell_area_upper_um2 [format %.9g $area_upper]
  m0_put $fh stdcell_area_bottom_um2 [format %.9g $area_bottom]
  m0_put $fh stdcell_area_unknown_um2 [format %.9g $area_unknown]
  if {$drc_report ne "" && [file exists $drc_report]} {
    m0_put $fh drc_violations [_count_route_drc_violations $drc_report]
    m0_put $fh drc_quality "native detailed-route report supplied with input checkpoint"
    m0_put $fh drc_report [file normalize $drc_report]
  } else {
    m0_put $fh drc_violations NA
    m0_put $fh drc_quality $drc_reason
    m0_put $fh drc_report NA
  }
  close $fh
  puts "AGENTICECO_M0_METRICS $phase $report_path"
}

set input_odb [m0_require_env M0_INPUT_ODB]
set input_sdc [m0_require_env M0_INPUT_SDC]
set run_dir [m0_require_env M0_RUN_DIR]
set do_resize [expr {[info exists ::env(M0_RESIZE_INSTANCE)] &&
                     $::env(M0_RESIZE_INSTANCE) ne ""}]

if {![file isfile $input_odb]} {
  error "input ODB does not exist: $input_odb"
}
if {![file isfile $input_sdc]} {
  error "input SDC does not exist: $input_sdc"
}

source $::env(OPENROAD_SCRIPTS_DIR)/load.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/util.tcl
load_design $input_odb $input_sdc "AgenticECO edit load"
source $::env(OPENROAD_SCRIPTS_DIR)/placement_utils.tcl
source $::env(OPENROAD_SCRIPTS_DIR)/final_util.tcl

set_propagated_clock [all_clocks]
if {[llength [all_clocks]] == 0} {
  error "input SDC created no clocks; refusing to emit misleading STA metrics"
}

# Direct OpenRCX extraction after read_db crashes this pinned OpenROAD build on
# the GCD 5_route.odb.  TaiWei's native final stage avoids that code path by
# rebuilding the design from DEF.  The edit runner stays ODB-native and therefore uses the
# same global-route estimate before and after the action; both values are real
# tool outputs but explicitly provisional, not routed-RC signoff numbers.
set baseline_timing_quality "global-route parasitic estimate from routed ODB; provisional"
estimate_parasitics -global_routing
_configure_openroad_power_activity_for_eval

set baseline_drc ""
if {[info exists ::env(M0_BASELINE_DRC_REPORT)]} {
  set baseline_drc $::env(M0_BASELINE_DRC_REPORT)
}
m0_write_inventory baseline
array set m0_safe_actions [m0_write_safe_candidates]
set pre_structure [m0_structural_snapshot pre]
m0_write_metrics baseline $baseline_timing_quality $baseline_drc \
  "NA: no native detailed-route DRC report supplied" \
  "physical routed geometry in input ODB"

if {!$do_resize} {
  puts "AGENTICECO_M0_BASELINE_ONLY 1"
  exit
}

set instance_name [m0_require_env M0_RESIZE_INSTANCE]
set target_name [m0_require_env M0_RESIZE_MASTER]
if {![info exists m0_safe_actions("$instance_name|$target_name")]} {
  error "safe-candidate allow-list rejected action: $instance_name -> $target_name"
}
set block [ord::get_db_block]
set inst [$block findInst $instance_name]
if {$inst eq "NULL"} {
  error "resize instance not found: $instance_name"
}
set old_master [$inst getMaster]
set old_name [$old_master getName]
set target_master [_find_master_by_name $target_name]
if {$target_master eq ""} {
  error "target physical master not found: $target_name"
}
set old_tier [m0_tier_from_master_name $old_name]
set target_tier [m0_tier_from_master_name $target_name]
if {$old_tier eq "unknown" || $target_tier eq "unknown" || $old_tier ne $target_tier} {
  error "same-tier guard rejected $instance_name: $old_name($old_tier) -> $target_name($target_tier)"
}
if {$old_name eq $target_name} {
  error "resize is a no-op: $instance_name already uses $target_name"
}

# Start the listener before the edit so GRT sees exactly the modified nets.
global_route -start_incremental
set replaced [replace_cell $instance_name $target_name]
if {!$replaced} {
  error "replace_cell rejected non-equivalent Liberty ports: $old_name -> $target_name"
}
set actual_name [[[$block findInst $instance_name] getMaster] getName]
if {$actual_name ne $target_name} {
  error "replace_cell postcondition failed: expected $target_name, got $actual_name"
}

# The merged 3D database projects both tiers into one XY plane.  Running DPL
# with every tier movable makes legal cells on opposite tiers look like 2D
# overlaps.  Restrict legalization to the edited instance and restore all
# placement statuses afterward; this is the surgical ECO scope.
set saved_placement_statuses {}
foreach db_inst [$block getInsts] {
  lappend saved_placement_statuses [list $db_inst [$db_inst getPlacementStatus]]
  if {[$db_inst getName] eq $instance_name} {
    $db_inst setPlacementStatus PLACED
  } else {
    $db_inst setPlacementStatus FIRM
  }
}
detailed_placement
foreach saved $saved_placement_statuses {
  lassign $saved db_inst placement_status
  $db_inst setPlacementStatus $placement_status
}
set congestion_report [file join $run_dir candidate_congestion.rpt]
global_route -end_incremental -congestion_report_file $congestion_report
estimate_parasitics -global_routing
_configure_openroad_power_activity_for_eval

set action_fh [open [file join $run_dir action.tsv] {WRONLY CREAT EXCL}]
m0_put $action_fh action replace_cell
m0_put $action_fh instance $instance_name
m0_put $action_fh from_master $old_name
m0_put $action_fh to_master $target_name
m0_put $action_fh tier $old_tier
m0_put $action_fh legalization detailed_placement_target_only
m0_put $action_fh routing incremental_global_route
close $action_fh

m0_write_inventory candidate
set post_structure [m0_structural_snapshot post]
m0_check_structural_delta $pre_structure $post_structure $instance_name $old_name $target_name
m0_write_metrics candidate "incremental global-route parasitic estimate; provisional" "" \
  "NA: full detailed route was intentionally not run" \
  "pre-DRT routed geometry; not a candidate DRC/HBT gate"

set output_odb [file join $run_dir candidate.odb]
write_db $output_odb
puts "AGENTICECO_M0_OUTPUT_ODB $output_odb"
exit
