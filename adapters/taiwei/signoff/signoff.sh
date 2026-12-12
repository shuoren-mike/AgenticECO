#!/usr/bin/env bash
# ============================================================================
# PINNED TOOL: signoff.sh  (drc_check + sta_report + power_report)
# ----------------------------------------------------------------------------
# One DEF-reload full signoff = ONE signoff attempt (contract budget <=3/arm).
# Drives adapters/taiwei/signoff_final.tcl
# (fresh-DEF OpenRCX extract + max/min STA + report_power + DRC recount + HBT
# via count) via adapters/taiwei/full_route_runner.mk on the TaiWei pinned OpenROAD
# (305d3ba2). Engine source untouched. All three of the agent tool names
# drc_check / sta_report / power_report resolve to ONE call of this script.
#
# USAGE:
#   adapters/taiwei/signoff/signoff.sh <ROUTED_DEF> <SDC> <DRC_RPT> <DESIGN_CONFIG> \
#       <OUTDIR> [THREADS=8]
#
# Per-design DESIGN_CONFIG (asap7 folded-3D; must match the episode):
#   gcd  -> adapters/taiwei/cases/gcd_asap7_3d/config3d.mk
#   i2c  -> adapters/taiwei/cases/i2c_gpio_asap7_3d/config3d.mk
#   uart -> adapters/taiwei/cases/uart_asap7_3d/config3d.mk
#   (DRC_RPT is the route_drc.rpt that produced ROUTED_DEF; signoff_final recounts
#    it. Pass a routed ODB's DEF; SDC = the episode routed.sdc.)
#
# OUTPUTS in OUTDIR (all real tool files):
#   final_metrics.tsv  wns_max/tns_max/failing_endpoints_max/wns_min/...
#                      /drc_violations/hbt_physical_vias/... (tab kv)
#   timing.rpt timing_min.rpt   report_checks max/min full clock expanded
#   power.rpt          report_power -digits 9 (Total row col4 = Watts)
#   extracted.spef final.odb final.def wire_length.rpt
#   signoff_request.txt  input DEF/SDC sha256 + design_config (provenance)
#   signoff_status.txt   signoff_return_code + wall seconds
# Exit code = OpenROAD return code (0 = signoff ran).
# ============================================================================
set -euo pipefail
DEF="$1"; SDC="$2"; DRC="$3"; CONFIG="$4"; OUTDIR="$5"; THREADS="${6:-8}"
TAIWEI_ROOT="${TAIWEI_ROOT:-$(cd "$(dirname "$0")/../../../third_party/TaiWei" && pwd)}"
PIN3D="${TAIWEI_ROOT}/TaiWei-Pin-3D"
OPENROAD_EXE="${TAIWEI_ROOT}/ORFS-Research/tools/install/OpenROAD/bin/openroad"
BACKEND="${AGENTICECO_ADAPTER:-$(cd "$(dirname "$0")/.." && pwd)}"
for f in "$DEF" "$SDC" "$DRC" "$CONFIG"; do
  [[ -f "$f" ]] || { echo "missing input: $f" >&2; exit 2; }
done
# make -C $PIN3D changes dir, so all inputs must be absolute (accept relative
# args and normalize; original callers always passed absolute paths).
DEF="$(realpath "$DEF")"; SDC="$(realpath "$SDC")"
DRC="$(realpath "$DRC")"; CONFIG="$(realpath "$CONFIG")"
mkdir -p "$OUTDIR"
OUTDIR="$(realpath "$OUTDIR")"   # signoff_final writes here after make -C cds away
unset LD_LIBRARY_PATH || true
export PYTHONNOUSERSITE=1
export USE_FLOW=openroad
export M1_ROUTED_DEF="$DEF"
export M1_ROUTED_SDC="$SDC"
export M1_DRC_REPORT="$DRC"
export M1_FINAL_DIR="$OUTDIR"
export M1_FINAL_TCL="${BACKEND}/signoff_final.tcl"
export OPENROAD_EXE
{
  printf 'input_def_sha256=%s\n' "$(sha256sum "$DEF" | awk '{print $1}')"
  printf 'input_sdc_sha256=%s\n' "$(sha256sum "$SDC" | awk '{print $1}')"
  printf 'design_config=%s\n' "$CONFIG"
} | tee "${OUTDIR}/signoff_request.txt"
START="$(date +%s)"
set +e
make --no-print-directory -C "$PIN3D" -f Makefile -f "${BACKEND}/full_route_runner.mk" \
  USE_FLOW=openroad DESIGN_CONFIG="$CONFIG" \
  M1_FINAL_DIR="$OUTDIR" M1_FINAL_TCL="${BACKEND}/signoff_final.tcl" \
  NUM_CORES="$THREADS" OPENROAD_EXE="$OPENROAD_EXE" \
  agenticeco-taiwei-signoff-final 2>&1 | tee "${OUTDIR}/signoff.log"
RC=${PIPESTATUS[0]}
set -e
END="$(date +%s)"
printf 'signoff_return_code=%s\nsignoff_wall_seconds=%s\n' "$RC" "$((END-START))" \
  | tee "${OUTDIR}/signoff_status.txt"
exit "$RC"
