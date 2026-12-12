# AgenticECO eco_route helper: apply recorded instance relocations to a
# ROUTED checkpoint WITHOUT destroying any routing.  This is the prep step
# for replaying a historical ECO under eco_route: the victims' stale wiring
# stays in the database here and is stripped later by make_probe_def.py.
#
# Env:
#   ECOR_INPUT_ODB   routed pre-edit checkpoint (.odb)
#   ECOR_MOVES       comma list of name:x_um:y_um (orientation unchanged)
#   ECOR_OUT_ODB     output checkpoint (must not exist)
#   ECOR_OUT_DEF     output DEF (must not exist)
#   ECOR_RECEIPT     receipt TSV (must not exist)

proc ecor_require {name} {
  if {![info exists ::env($name)] || $::env($name) eq ""} {
    error "missing required environment variable $name"
  }
  return $::env($name)
}

set input_odb [ecor_require ECOR_INPUT_ODB]
set moves_spec [ecor_require ECOR_MOVES]
set out_odb [ecor_require ECOR_OUT_ODB]
set out_def [ecor_require ECOR_OUT_DEF]
set receipt_path [ecor_require ECOR_RECEIPT]
foreach p [list $out_odb $out_def $receipt_path] {
  if {[file exists $p]} { error "refusing to overwrite existing $p" }
}

read_db $input_odb
set block [ord::get_db_block]
set dbu [[ord::get_db_tech] getDbUnitsPerMicron]

set receipt [open $receipt_path {WRONLY CREAT EXCL}]
puts $receipt "instance\tmaster\torient\told_x_dbu\told_y_dbu\tnew_x_dbu\tnew_y_dbu"

foreach spec [split $moves_spec ","] {
  set parts [split $spec ":"]
  if {[llength $parts] != 3} { error "bad move spec '$spec' (want name:x_um:y_um)" }
  lassign $parts name x_um y_um
  set inst [$block findInst $name]
  if {$inst eq "NULL"} { error "instance $name not found" }
  set new_x [expr {int(round($x_um * $dbu))}]
  set new_y [expr {int(round($y_um * $dbu))}]
  lassign [$inst getLocation] old_x old_y
  $inst setLocation $new_x $new_y
  lassign [$inst getLocation] got_x got_y
  if {$got_x != $new_x || $got_y != $new_y} {
    error "relocation of $name landed at ($got_x,$got_y), wanted ($new_x,$new_y)"
  }
  puts $receipt "$name\t[[$inst getMaster] getName]\t[$inst getOrient]\t$old_x\t$old_y\t$new_x\t$new_y"
  puts "AGENTICECO_ECOR_MOVE $name ($old_x,$old_y) -> ($new_x,$new_y)"
}
close $receipt

write_db $out_odb
write_def $out_def
puts "AGENTICECO_ECOR_APPLY_MOVES_DONE moves=[llength [split $moves_spec ","]]"
exit
