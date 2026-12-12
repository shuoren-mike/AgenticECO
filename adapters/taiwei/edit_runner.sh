#!/usr/bin/env bash
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${BACKEND_DIR}/../.." && pwd)"
TAIWEI_ROOT_DEFAULT="$(cd "$(dirname "$0")/../../third_party/TaiWei" 2>/dev/null && pwd)"
TAIWEI_ROOT="${TAIWEI_ROOT:-${TAIWEI_ROOT_DEFAULT}}"
PIN3D="${TAIWEI_ROOT}/TaiWei-Pin-3D"
RUN_ROOT="${REPO_ROOT}/workspace/taiwei_runs"
THREADS="${NUM_CORES:-4}"
LABEL="edit"
INPUT_ODB=""
INPUT_SDC=""
DESIGN_CONFIG=""
BASELINE_DRC_REPORT=""
BASELINE_NATIVE_SUMMARY=""
RESIZE_INSTANCE=""
RESIZE_MASTER=""
PLANNER_RECORD=""

usage() {
  printf '%s\n' \
    "Usage: $0 --odb FILE --sdc FILE --design-config FILE [options]" \
    "" \
    "Options:" \
    "  --baseline-drc-report FILE   Native DRT report belonging to input ODB" \
    "  --baseline-native-summary FILE  Native TaiWei final_summary.txt reference" \
    "  --instance NAME --master NAME  Explicit same-tier replace_cell action" \
    "  --planner-record FILE         Validated parsed_action.json provenance" \
    "  --run-root DIR               Default: workspace/taiwei_runs" \
    "  --label TEXT                 Run-directory label (default: edit)" \
    "  --threads N                  OpenROAD threads (default: 4)" \
    "  --taiwei-root DIR            TaiWei meta-repository root" \
    "  -h, --help"
}

while (($#)); do
  case "$1" in
    --odb) INPUT_ODB="$2"; shift 2 ;;
    --sdc) INPUT_SDC="$2"; shift 2 ;;
    --design-config) DESIGN_CONFIG="$2"; shift 2 ;;
    --baseline-drc-report) BASELINE_DRC_REPORT="$2"; shift 2 ;;
    --baseline-native-summary) BASELINE_NATIVE_SUMMARY="$2"; shift 2 ;;
    --instance) RESIZE_INSTANCE="$2"; shift 2 ;;
    --master) RESIZE_MASTER="$2"; shift 2 ;;
    --planner-record) PLANNER_RECORD="$2"; shift 2 ;;
    --run-root) RUN_ROOT="$2"; shift 2 ;;
    --label) LABEL="$2"; shift 2 ;;
    --threads) THREADS="$2"; shift 2 ;;
    --taiwei-root) TAIWEI_ROOT="$2"; PIN3D="${2}/TaiWei-Pin-3D"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'Unknown argument: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "${INPUT_ODB}" || -z "${INPUT_SDC}" || -z "${DESIGN_CONFIG}" ]]; then
  usage >&2
  exit 2
fi
if { [[ -n "${RESIZE_INSTANCE}" ]] && [[ -z "${RESIZE_MASTER}" ]]; } ||
   { [[ -z "${RESIZE_INSTANCE}" ]] && [[ -n "${RESIZE_MASTER}" ]]; }; then
  printf '%s\n' '--instance and --master must be supplied together' >&2
  exit 2
fi
if [[ ! "${THREADS}" =~ ^[1-9][0-9]*$ ]]; then
  printf 'Invalid --threads value: %s\n' "${THREADS}" >&2
  exit 2
fi

INPUT_ODB="$(realpath "${INPUT_ODB}")"
INPUT_SDC="$(realpath "${INPUT_SDC}")"
DESIGN_CONFIG="$(realpath "${DESIGN_CONFIG}")"
if [[ -n "${BASELINE_DRC_REPORT}" ]]; then
  BASELINE_DRC_REPORT="$(realpath "${BASELINE_DRC_REPORT}")"
fi
if [[ -n "${BASELINE_NATIVE_SUMMARY}" ]]; then
  BASELINE_NATIVE_SUMMARY="$(realpath "${BASELINE_NATIVE_SUMMARY}")"
fi
if [[ -n "${PLANNER_RECORD}" ]]; then
  PLANNER_RECORD="$(realpath "${PLANNER_RECORD}")"
fi
RUN_ROOT="$(realpath -m "${RUN_ROOT}")"
LABEL="$(printf '%s' "${LABEL}" | tr -cs 'A-Za-z0-9._-' '_')"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)-$$"
RUN_DIR="${RUN_ROOT}/${STAMP}-${LABEL}"

mkdir -p "${RUN_ROOT}"
mkdir "${RUN_DIR}"

unset LD_LIBRARY_PATH
export PYTHONNOUSERSITE=1
export NUM_CORES="${THREADS}"
export FLOW_HOME="${PIN3D}"
export PLATFORM_HOME="${PIN3D}/platforms"
export WORK_HOME="${RUN_DIR}/native_work"
export M0_RUN_DIR="${RUN_DIR}"
export M0_INPUT_ODB="${INPUT_ODB}"
export M0_INPUT_SDC="${INPUT_SDC}"
export M0_BASELINE_DRC_REPORT="${BASELINE_DRC_REPORT}"
export M0_RESIZE_INSTANCE="${RESIZE_INSTANCE}"
export M0_RESIZE_MASTER="${RESIZE_MASTER}"
export M0_TCL="${BACKEND_DIR}/edit_runner.tcl"

OPENROAD_EXE="${OPENROAD_EXE:-${TAIWEI_ROOT}/ORFS-Research/tools/install/OpenROAD/bin/openroad}"
export OPENROAD_EXE
OPENROAD_VERSION="$(${OPENROAD_EXE} -version 2>&1 | head -n 1)"

printf '%s\n' \
  "run_dir=${RUN_DIR}" \
  "input_odb=${INPUT_ODB}" \
  "input_sdc=${INPUT_SDC}" \
  "design_config=${DESIGN_CONFIG}" \
  "baseline_drc_report=${BASELINE_DRC_REPORT:-NA}" \
  "baseline_native_summary=${BASELINE_NATIVE_SUMMARY:-NA}" \
  "resize_instance=${RESIZE_INSTANCE:-NA}" \
  "resize_master=${RESIZE_MASTER:-NA}" \
  "planner_record=${PLANNER_RECORD:-NA}" \
  "openroad=${OPENROAD_VERSION}" \
  "threads=${THREADS}" | tee "${RUN_DIR}/request.txt"

set +e
make --no-print-directory \
  -C "${PIN3D}" \
  -f Makefile \
  -f "${BACKEND_DIR}/edit_runner.mk" \
  DESIGN_CONFIG="${DESIGN_CONFIG}" \
  M0_RUN_DIR="${RUN_DIR}" \
  M0_TCL="${M0_TCL}" \
  NUM_CORES="${THREADS}" \
  OPENROAD_EXE="${OPENROAD_EXE}" \
  agenticeco-taiwei-edit 2>&1 | tee "${RUN_DIR}/openroad.log"
OPENROAD_RC=${PIPESTATUS[0]}
set -e

FINALIZE_ARGS=(
  --run-dir "${RUN_DIR}"
  --input-odb "${INPUT_ODB}"
  --input-sdc "${INPUT_SDC}"
  --design-config "${DESIGN_CONFIG}"
  --return-code "${OPENROAD_RC}"
  --openroad-version "${OPENROAD_VERSION}"
)
if [[ -n "${BASELINE_DRC_REPORT}" ]]; then
  FINALIZE_ARGS+=(--baseline-drc-report "${BASELINE_DRC_REPORT}")
fi
if [[ -n "${BASELINE_NATIVE_SUMMARY}" ]]; then
  FINALIZE_ARGS+=(--baseline-native-summary "${BASELINE_NATIVE_SUMMARY}")
fi
if [[ -n "${RESIZE_INSTANCE}" ]]; then
  FINALIZE_ARGS+=(--instance "${RESIZE_INSTANCE}" --master "${RESIZE_MASTER}")
fi
if [[ -n "${PLANNER_RECORD}" ]]; then
  FINALIZE_ARGS+=(--planner-record "${PLANNER_RECORD}")
fi
python3 "${BACKEND_DIR}/finalize_edit.py" "${FINALIZE_ARGS[@]}"

printf 'AgenticECO TaiWei edit run: %s\n' "${RUN_DIR}"
exit "${OPENROAD_RC}"
