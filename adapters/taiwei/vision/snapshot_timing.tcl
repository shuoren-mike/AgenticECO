# AgenticECO-owned, read-only TaiWei final/timing snapshot.

foreach required {
  A4ECO_FINAL_ODB A4ECO_FINAL_SDC A4ECO_FINAL_SPEF
  A4ECO_LIBERTY_LIST A4ECO_SNAPSHOT_DIR A4ECO_IMAGE_WIDTH
} {
  if {![info exists ::env($required)] || $::env($required) eq ""} {
    error "missing required environment variable $required"
  }
}

# OpenDB does not serialize OpenSTA Liberty libraries.  Re-load the exact
# TaiWei upper/bottom libraries before attaching SDC and SPEF.
foreach liberty [split $::env(A4ECO_LIBERTY_LIST) "\n"] {
  if {$liberty ne ""} {
    read_liberty $liberty
  }
}
read_db $::env(A4ECO_FINAL_ODB)
read_sdc $::env(A4ECO_FINAL_SDC)
read_spef $::env(A4ECO_FINAL_SPEF)

set output_dir $::env(A4ECO_SNAPSHOT_DIR)
set width $::env(A4ECO_IMAGE_WIDTH)
file mkdir $output_dir

# Reuse and verify the route renderer's exact area, avoiding the web
# renderer's implicit 5% margin and making normalized coordinates invertible.
set geometry_path [file join $output_dir render_geometry.tsv]
set geometry_handle [open $geometry_path r]
gets $geometry_handle geometry_header
gets $geometry_handle geometry_row
close $geometry_handle
set geometry_fields [split $geometry_row "\t"]
if {[llength $geometry_fields] != 7} {
  error "render_geometry.tsv has an invalid row"
}
set render_area [lrange $geometry_fields 0 3]
set bbox [[ord::get_db_block] getBBox]
set final_area [list \
  [format "%.9f" [ord::dbu_to_microns [$bbox xMin]]] \
  [format "%.9f" [ord::dbu_to_microns [$bbox yMin]]] \
  [format "%.9f" [ord::dbu_to_microns [$bbox xMax]]] \
  [format "%.9f" [ord::dbu_to_microns [$bbox yMax]]]]
if {$final_area ne $render_area} {
  error "route/final checkpoint bounding boxes differ: $render_area vs $final_area"
}

# A direct final-checkpoint image.  OpenROAD's web renderer does not currently
# include gui::show_worst_path overlays, so this artifact is not labelled a
# timing-path image.
save_image -web -area $render_area -width $width \
  -display_option {net_power false} \
  -display_option {net_ground false} \
  [file join $output_dir final_geometry.png]

set timing_report [file join $output_dir timing_checks.rpt]
set report_handle [open $timing_report w]
puts $report_handle "AgenticECO final checkpoint timing report"
close $report_handle
report_wns >> $timing_report
report_tns >> $timing_report
report_checks -path_delay max -group_count 5 \
  -fields {slew cap input net fanout} -format full_clock_expanded \
  >> $timing_report

puts "A4ECO_TIMING_SNAPSHOT_OK"
