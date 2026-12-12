#!/usr/bin/env bash
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${BACKEND_DIR}/../.." && pwd)"
TAIWEI_ROOT="${TAIWEI_ROOT:-$(cd "$(dirname "$0")/../../third_party/TaiWei" && pwd)}"
PIN3D="${TAIWEI_ROOT}/TaiWei-Pin-3D"
RUN_ROOT="${REPO_ROOT}/workspace/taiwei_runs"
DESIGN_CONFIG="${PIN3D}/designs/asap7_nangate45_3D/gcd/config.mk"
INPUT_ODB=""
INPUT_SDC="${PIN3D}/results/asap7_nangate45_3D/gcd/base/5_route.sdc"
LABEL="full-route"
THREADS="${NUM_CORES:-8}"
ORIGINAL_ARGS=("$@")

usage() {
  printf '%s\n' "Usage: $0 --odb FILE --label NAME [--sdc FILE] [--design-config FILE] [--threads N] [--run-root DIR]"
}

while (($#)); do
  case "$1" in
    --odb) INPUT_ODB="$2"; shift 2 ;;
    --sdc) INPUT_SDC="$2"; shift 2 ;;
    --label) LABEL="$2"; shift 2 ;;
    --threads) THREADS="$2"; shift 2 ;;
    --run-root) RUN_ROOT="$2"; shift 2 ;;
    --design-config) DESIGN_CONFIG="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'Unknown argument: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "${INPUT_ODB}" ]]; then
  usage >&2
  exit 2
fi
if [[ ! "${THREADS}" =~ ^[1-9][0-9]*$ ]]; then
  printf 'Invalid --threads: %s\n' "${THREADS}" >&2
  exit 2
fi

INPUT_ODB="$(realpath "${INPUT_ODB}")"
INPUT_SDC="$(realpath "${INPUT_SDC}")"
DESIGN_CONFIG="$(realpath "${DESIGN_CONFIG}")"
RUN_ROOT="$(realpath -m "${RUN_ROOT}")"
LABEL="$(printf '%s' "${LABEL}" | tr -cs 'A-Za-z0-9._-' '_')"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)-$$"
if [[ -n "${M1_FROZEN_RUN_DIR:-}" ]]; then
  RUN_DIR="$(realpath "${M1_FROZEN_RUN_DIR}")"
else
  RUN_DIR="${RUN_ROOT}/${STAMP}-${LABEL}"
fi
ROUTE_DIR="${RUN_DIR}/route"
FINAL_DIR="${RUN_DIR}/final"

if [[ -z "${M1_FROZEN_RUN_DIR:-}" ]]; then
  mkdir -p "${RUN_ROOT}"
  mkdir "${RUN_DIR}"
  mkdir "${RUN_DIR}/frozen_sources"
  cp "${BASH_SOURCE[0]}" "${RUN_DIR}/frozen_sources/full_route_runner.sh"
  cp "${BACKEND_DIR}/full_route_runner.mk" "${RUN_DIR}/frozen_sources/full_route_runner.mk"
  cp "${BACKEND_DIR}/full_route.tcl" "${RUN_DIR}/frozen_sources/full_route.tcl"
  cp "${BACKEND_DIR}/signoff_final.tcl" "${RUN_DIR}/frozen_sources/signoff_final.tcl"
  cp "${BACKEND_DIR}/finalize_full_route.py" "${RUN_DIR}/frozen_sources/finalize_full_route.py"
  exec env M1_FROZEN_RUN_DIR="${RUN_DIR}" \
    bash "${RUN_DIR}/frozen_sources/full_route_runner.sh" "${ORIGINAL_ARGS[@]}"
fi
mkdir "${ROUTE_DIR}"
mkdir "${FINAL_DIR}"

unset LD_LIBRARY_PATH
export PYTHONNOUSERSITE=1
export USE_FLOW=openroad
export FLOW_HOME="${PIN3D}"
export PLATFORM_HOME="${PIN3D}/platforms"
export WORK_HOME="${RUN_DIR}/native_work"
export NUM_CORES="${THREADS}"
export M1_INPUT_ODB="${INPUT_ODB}"
export M1_INPUT_SDC="${INPUT_SDC}"
export M1_ROUTE_DIR="${ROUTE_DIR}"
export M1_FINAL_DIR="${FINAL_DIR}"
export M1_ROUTE_TCL="${BACKEND_DIR}/full_route.tcl"
export M1_FINAL_TCL="${BACKEND_DIR}/signoff_final.tcl"
OPENROAD_EXE="${OPENROAD_EXE:-${TAIWEI_ROOT}/ORFS-Research/tools/install/OpenROAD/bin/openroad}"
export OPENROAD_EXE
OPENROAD_VERSION="$(${OPENROAD_EXE} -version 2>&1 | head -n 1)"

{
  printf 'run_dir=%s\n' "${RUN_DIR}"
  printf 'input_odb=%s\n' "${INPUT_ODB}"
  printf 'input_odb_sha256=%s\n' "$(sha256sum "${INPUT_ODB}" | awk '{print $1}')"
  printf 'input_sdc=%s\n' "${INPUT_SDC}"
  printf 'input_sdc_sha256=%s\n' "$(sha256sum "${INPUT_SDC}" | awk '{print $1}')"
  printf 'design_config=%s\n' "${DESIGN_CONFIG}"
  printf 'openroad=%s\n' "${OPENROAD_VERSION}"
  printf 'threads=%s\n' "${THREADS}"
} | tee "${RUN_DIR}/request.txt"

ROUTE_START="$(date +%s)"
set +e
make --no-print-directory -C "${PIN3D}" -f Makefile -f "${BACKEND_DIR}/full_route_runner.mk" \
  USE_FLOW=openroad \
  DESIGN_CONFIG="${DESIGN_CONFIG}" \
  M1_ROUTE_DIR="${ROUTE_DIR}" \
  M1_ROUTE_TCL="${M1_ROUTE_TCL}" \
  NUM_CORES="${THREADS}" \
  OPENROAD_EXE="${OPENROAD_EXE}" \
  agenticeco-taiwei-full-route 2>&1 | tee "${ROUTE_DIR}/openroad.log"
ROUTE_RC=${PIPESTATUS[0]}
set -e
ROUTE_END="$(date +%s)"
printf 'route_return_code=%s\nroute_wall_seconds=%s\n' "${ROUTE_RC}" "$((ROUTE_END - ROUTE_START))" | tee "${ROUTE_DIR}/STATUS"

FINAL_RC=125
FINAL_START=0
FINAL_END=0
if [[ "${ROUTE_RC}" -eq 0 ]]; then
  export M1_ROUTED_DEF="${ROUTE_DIR}/routed.def"
  export M1_ROUTED_SDC="${ROUTE_DIR}/routed.sdc"
  export M1_DRC_REPORT="${ROUTE_DIR}/route_drc.rpt"
  FINAL_START="$(date +%s)"
  set +e
  make --no-print-directory -C "${PIN3D}" -f Makefile -f "${BACKEND_DIR}/full_route_runner.mk" \
    USE_FLOW=openroad \
    DESIGN_CONFIG="${DESIGN_CONFIG}" \
    M1_FINAL_DIR="${FINAL_DIR}" \
    M1_FINAL_TCL="${M1_FINAL_TCL}" \
    NUM_CORES="${THREADS}" \
    OPENROAD_EXE="${OPENROAD_EXE}" \
    agenticeco-taiwei-signoff-final 2>&1 | tee "${FINAL_DIR}/openroad.log"
  FINAL_RC=${PIPESTATUS[0]}
  set -e
  FINAL_END="$(date +%s)"
fi
printf 'final_return_code=%s\nfinal_wall_seconds=%s\n' "${FINAL_RC}" "$((FINAL_END - FINAL_START))" | tee "${FINAL_DIR}/STATUS"

{
  printf 'route_return_code=%s\n' "${ROUTE_RC}"
  printf 'final_return_code=%s\n' "${FINAL_RC}"
  if [[ -f "${ROUTE_DIR}/routed.odb" ]]; then
    printf 'routed_odb_sha256=%s\n' "$(sha256sum "${ROUTE_DIR}/routed.odb" | awk '{print $1}')"
  else
    printf 'routed_odb_sha256=NA\n'
  fi
  if [[ -f "${ROUTE_DIR}/routed.def" ]]; then
    printf 'routed_def_sha256=%s\n' "$(sha256sum "${ROUTE_DIR}/routed.def" | awk '{print $1}')"
  else
    printf 'routed_def_sha256=NA\n'
  fi
  printf 'accepted_eco=false\n'
  printf 'acceptance_reason=full-reroute comparison arm only; LEC not run and clean gates not assumed\n'
} | tee "${RUN_DIR}/STATUS"

python3 "${BACKEND_DIR}/finalize_full_route.py" --run-dir "${RUN_DIR}"

printf 'AgenticECO TaiWei full-reroute run: %s\n' "${RUN_DIR}"
if [[ "${ROUTE_RC}" -ne 0 ]]; then
  exit "${ROUTE_RC}"
fi
exit "${FINAL_RC}"
