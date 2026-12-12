#!/usr/bin/env bash
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${BACKEND_DIR}/../.." && pwd)"
TAIWEI_ROOT="${TAIWEI_ROOT:-$(cd "$(dirname "$0")/../../third_party/TaiWei" && pwd)}"
PIN3D="${TAIWEI_ROOT}/TaiWei-Pin-3D"
DESIGN_CONFIG="${PIN3D}/designs/asap7_nangate45_3D/gcd/config.mk"
OPENROAD_EXE="${OPENROAD_EXE:-${TAIWEI_ROOT}/ORFS-Research/tools/install/OpenROAD/bin/openroad}"
THREADS="${NUM_CORES:-8}"
RUN_DIR=""

while (($#)); do
  case "$1" in
    --run-dir) RUN_DIR="$2"; shift 2 ;;
    --threads) THREADS="$2"; shift 2 ;;
    *) printf 'Usage: %s --run-dir M1_RUN_DIR [--threads N]\n' "$0" >&2; exit 2 ;;
  esac
done
if [[ -z "${RUN_DIR}" ]]; then
  printf 'Usage: %s --run-dir M1_RUN_DIR [--threads N]\n' "$0" >&2
  exit 2
fi
RUN_DIR="$(realpath "${RUN_DIR}")"
ROUTE_DIR="${RUN_DIR}/route"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)-$$"
RETRY_DIR="${RUN_DIR}/final_retry_${STAMP}"
mkdir "${RETRY_DIR}"

for required in routed.def routed.sdc route_drc.rpt; do
  if [[ ! -f "${ROUTE_DIR}/${required}" ]]; then
    printf 'Missing completed route artifact: %s\n' "${ROUTE_DIR}/${required}" >&2
    exit 2
  fi
done

unset LD_LIBRARY_PATH
export PYTHONNOUSERSITE=1
export USE_FLOW=openroad
export FLOW_HOME="${PIN3D}"
export PLATFORM_HOME="${PIN3D}/platforms"
export WORK_HOME="${RETRY_DIR}/native_work"
export NUM_CORES="${THREADS}"
export M1_ROUTED_DEF="${ROUTE_DIR}/routed.def"
export M1_ROUTED_SDC="${ROUTE_DIR}/routed.sdc"
export M1_DRC_REPORT="${ROUTE_DIR}/route_drc.rpt"
export M1_FINAL_DIR="${RETRY_DIR}"
export M1_FINAL_TCL="${BACKEND_DIR}/signoff_final.tcl"
export OPENROAD_EXE

{
  printf 'source_run_dir=%s\n' "${RUN_DIR}"
  printf 'routed_def_sha256=%s\n' "$(sha256sum "${M1_ROUTED_DEF}" | awk '{print $1}')"
  printf 'routed_sdc_sha256=%s\n' "$(sha256sum "${M1_ROUTED_SDC}" | awk '{print $1}')"
  printf 'use_flow=openroad\n'
  printf 'reason=retry after preserved generic-LEF DEF-load failure\n'
} | tee "${RETRY_DIR}/request.txt"

START="$(date +%s)"
set +e
make --no-print-directory -C "${PIN3D}" -f Makefile -f "${BACKEND_DIR}/full_route_runner.mk" \
  USE_FLOW=openroad \
  DESIGN_CONFIG="${DESIGN_CONFIG}" \
  M1_FINAL_DIR="${RETRY_DIR}" \
  M1_FINAL_TCL="${M1_FINAL_TCL}" \
  NUM_CORES="${THREADS}" \
  OPENROAD_EXE="${OPENROAD_EXE}" \
  agenticeco-taiwei-signoff-final 2>&1 | tee "${RETRY_DIR}/openroad.log"
RC=${PIPESTATUS[0]}
set -e
END="$(date +%s)"
{
  printf 'final_return_code=%s\n' "${RC}"
  printf 'final_wall_seconds=%s\n' "$((END - START))"
  if [[ -f "${RETRY_DIR}/final.odb" ]]; then
    printf 'final_odb_sha256=%s\n' "$(sha256sum "${RETRY_DIR}/final.odb" | awk '{print $1}')"
  else
    printf 'final_odb_sha256=NA\n'
  fi
  if [[ -f "${RETRY_DIR}/extracted.spef" ]]; then
    printf 'spef_sha256=%s\n' "$(sha256sum "${RETRY_DIR}/extracted.spef" | awk '{print $1}')"
  else
    printf 'spef_sha256=NA\n'
  fi
} | tee "${RETRY_DIR}/STATUS"
printf 'AgenticECO TaiWei signoff retry: %s\n' "${RETRY_DIR}"
exit "${RC}"
