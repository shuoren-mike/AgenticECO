# Export one ODB checkpoint as a gate-level Verilog netlist for EQY.
#
# The surrounding Make invocation supplies TaiWei's exact two-tier Liberty
# configuration.  This script is intentionally read-only with respect to the
# input checkpoint and writes only into the fresh AgenticECO run directory.

proc require_env {name} {
  if {![info exists ::env($name)] || $::env($name) eq ""} {
    error "missing required environment variable $name"
  }
  return $::env($name)
}

set input_odb [require_env M05_INPUT_ODB]
set output_verilog [require_env M05_OUTPUT_VERILOG]
set metadata_path [require_env M05_METADATA]
set libraries_path [require_env M05_LIBRARIES]

if {![file isfile $input_odb]} {
  error "input ODB does not exist: $input_odb"
}
if {[file exists $output_verilog] || [file exists $metadata_path] ||
    [file exists $libraries_path]} {
  error "refusing to overwrite an existing equivalence-check artifact"
}

source $::env(OPENROAD_SCRIPTS_DIR)/read_liberty.tcl
read_db $input_odb

set top_cell [current_design]
if {$top_cell eq ""} {
  error "loaded ODB has no current design"
}

# TaiWei's GCD route checkpoint contains the logical cells only.  Do not
# guess a physical-cell removal pattern: an incorrect wildcard could remove
# functional logic and make a formal pass meaningless.
write_verilog $output_verilog

set fh [open $libraries_path {WRONLY CREAT EXCL}]
foreach lib_file $::env(LIB_FILES) {
  puts $fh [file normalize $lib_file]
}
close $fh

set block [ord::get_db_block]
set fh [open $metadata_path {WRONLY CREAT EXCL}]
puts $fh "top\t$top_cell"
puts $fh "instances\t[llength [$block getInsts]]"
puts $fh "nets\t[llength [$block getNets]]"
puts $fh "bterms\t[llength [$block getBTerms]]"
puts $fh "input_odb\t[file normalize $input_odb]"
puts $fh "output_verilog\t[file normalize $output_verilog]"
close $fh

puts "AGENTICECO_M05_LEC_EXPORT top=$top_cell verilog=$output_verilog"
