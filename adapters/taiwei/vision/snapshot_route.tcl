# AgenticECO-owned, read-only TaiWei route snapshot.
#
# This deliberately uses OpenROAD's web renderer.  The pinned TaiWei build can
# run `save_image -web` without Qt/Xvfb; ordinary `save_image` is not a valid
# headless path on the current host.

foreach required {A4ECO_ROUTE_ODB A4ECO_SNAPSHOT_DIR A4ECO_IMAGE_WIDTH} {
  if {![info exists ::env($required)] || $::env($required) eq ""} {
    error "missing required environment variable $required"
  }
}

read_db $::env(A4ECO_ROUTE_ODB)
if {![grt::have_routes]} {
  error "route checkpoint has no global-route guides (grt::have_routes=false)"
}

set output_dir $::env(A4ECO_SNAPSHOT_DIR)
set width $::env(A4ECO_IMAGE_WIDTH)
file mkdir $output_dir

set bbox [[ord::get_db_block] getBBox]
set x0 [format "%.9f" [ord::dbu_to_microns [$bbox xMin]]]
set y0 [format "%.9f" [ord::dbu_to_microns [$bbox yMin]]]
set x1 [format "%.9f" [ord::dbu_to_microns [$bbox xMax]]]
set y1 [format "%.9f" [ord::dbu_to_microns [$bbox yMax]]]
set render_area [list $x0 $y0 $x1 $y1]
set geometry_path [file join $output_dir render_geometry.tsv]
set geometry_handle [open $geometry_path {WRONLY CREAT EXCL}]
puts $geometry_handle "x0_um\ty0_um\tx1_um\ty1_um\timage_origin\tx_norm\ty_norm"
puts $geometry_handle "$x0\t$y0\t$x1\t$y1\ttop_left\t(x-x0)/(x1-x0)\t1-(y-y0)/(y1-y0)"
close $geometry_handle

# The all-geometry image is the main observation.  It is a direct web-renderer
# view of the routed ODB, not a reconstructed drawing.
save_image -web -area $render_area -width $width \
  [file join $output_dir route_geometry.png]

# Suppress cell/physical clutter to expose signal-route geometry.
save_image -web -area $render_area -width $width \
  -display_option {stdcells false} \
  -display_option {macros false} \
  -display_option {phys_fill false} \
  -display_option {phys_endcap false} \
  -display_option {phys_welltap false} \
  -display_option {phys_tie false} \
  -display_option {phys_antenna false} \
  -display_option {phys_cover false} \
  -display_option {phys_bump false} \
  -display_option {phys_other false} \
  -display_option {special_nets false} \
  -display_option {pins false} \
  -display_option {pin_markers false} \
  -display_option {blockages false} \
  -display_option {placement_blockages false} \
  -display_option {routing_obstructions false} \
  [file join $output_dir route_signal_geometry.png]

# Suppress routing to expose cell density and whitespace.  This is still a
# direct rendering from the same routed checkpoint.
save_image -web -area $render_area -width $width \
  -display_option {routing false} \
  -display_option {special_nets false} \
  -display_option {pins false} \
  -display_option {pin_markers false} \
  -display_option {net_signal false} \
  -display_option {net_power false} \
  -display_option {net_ground false} \
  -display_option {net_clock false} \
  -display_option {net_reset false} \
  -display_option {net_tieoff false} \
  -display_option {net_scan false} \
  -display_option {net_analog false} \
  [file join $output_dir placement_geometry.png]

# The web renderer has no heat-map layer.  Ask the OpenROAD heat-map providers
# for their raw CSV instead.  Failure is non-fatal and is recorded as NA by the
# Python manifest; it must never be replaced by invented data.
if {[catch {
  gui::dump_heatmap Routing [file join $output_dir routing_congestion.csv]
} message]} {
  puts "A4ECO_OPTIONAL_NA routing_congestion.csv $message"
} else {
  puts "A4ECO_OPTIONAL_OK routing_congestion.csv"
}
if {[catch {
  gui::dump_heatmap Placement [file join $output_dir placement_density.csv]
} message]} {
  puts "A4ECO_OPTIONAL_NA placement_density.csv $message"
} else {
  puts "A4ECO_OPTIONAL_OK placement_density.csv"
}

puts "A4ECO_ROUTE_SNAPSHOT_OK"
