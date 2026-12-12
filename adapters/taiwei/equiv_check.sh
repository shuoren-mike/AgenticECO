#!/usr/bin/env bash
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${BACKEND_DIR}/../.." && pwd)"
TAIWEI_ROOT="${TAIWEI_ROOT:-$(cd "$(dirname "$0")/../../third_party/TaiWei" && pwd)}"
PIN3D="${TAIWEI_ROOT}/TaiWei-Pin-3D"
RUN_ROOT="${REPO_ROOT}/workspace/taiwei_runs"
THREADS="${NUM_CORES:-4}"
BASELINE_ODB=""
CANDIDATE_ODB=""
DESIGN_CONFIG=""
LABEL="equiv-check"

usage() {
  printf '%s\n' \
    "Usage: $0 --baseline-odb FILE --candidate-odb FILE --design-config FILE [options]" \
    "  --run-root DIR  --label TEXT  --threads N  --taiwei-root DIR"
}

while (($#)); do
  case "$1" in
    --baseline-odb) BASELINE_ODB="$2"; shift 2 ;;
    --candidate-odb) CANDIDATE_ODB="$2"; shift 2 ;;
    --design-config) DESIGN_CONFIG="$2"; shift 2 ;;
    --run-root) RUN_ROOT="$2"; shift 2 ;;
    --label) LABEL="$2"; shift 2 ;;
    --threads) THREADS="$2"; shift 2 ;;
    --taiwei-root) TAIWEI_ROOT="$2"; PIN3D="$2/TaiWei-Pin-3D"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'Unknown argument: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "$BASELINE_ODB" || -z "$CANDIDATE_ODB" || -z "$DESIGN_CONFIG" ]]; then
  usage >&2
  exit 2
fi
if [[ ! "$THREADS" =~ ^[1-9][0-9]*$ ]]; then
  printf 'Invalid --threads value: %s\n' "$THREADS" >&2
  exit 2
fi

BASELINE_ODB="$(realpath "$BASELINE_ODB")"
CANDIDATE_ODB="$(realpath "$CANDIDATE_ODB")"
DESIGN_CONFIG="$(realpath "$DESIGN_CONFIG")"
RUN_ROOT="$(realpath -m "$RUN_ROOT")"
LABEL="$(printf '%s' "$LABEL" | tr -cs 'A-Za-z0-9._-' '_')"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)-$$"
RUN_DIR="$RUN_ROOT/$STAMP-$LABEL"
mkdir -p "$RUN_ROOT"
mkdir "$RUN_DIR"

OPENROAD_EXE="${OPENROAD_EXE:-$TAIWEI_ROOT/ORFS-Research/tools/install/OpenROAD/bin/openroad}"
# EQY needs a Yosys build its plugins were compiled against.  The Docker image
# installs a matching pair; elsewhere, point EQY_EXE / EQY_YOSYS_EXE at one.
YOSYS_EXE="${EQY_YOSYS_EXE:-${YOSYS_EXE:-yosys}}"
EQY_EXE="${EQY_EXE:-/usr/local/bin/eqy}"
OPENROAD_VERSION="$($OPENROAD_EXE -version 2>&1 | head -n 1)"
YOSYS_VERSION="$($YOSYS_EXE -V 2>&1 | head -n 1)"
EQY_VERSION="$($EQY_EXE --version 2>&1 | head -n 1)"

printf '%s\n' \
  "run_dir=$RUN_DIR" \
  "baseline_odb=$BASELINE_ODB" \
  "candidate_odb=$CANDIDATE_ODB" \
  "design_config=$DESIGN_CONFIG" \
  "openroad=$OPENROAD_VERSION" \
  "yosys=$YOSYS_VERSION" \
  "eqy=$EQY_VERSION" \
  "threads=$THREADS" | tee "$RUN_DIR/request.txt"

unset LD_LIBRARY_PATH
export PYTHONNOUSERSITE=1
export NUM_CORES="$THREADS"
export FLOW_HOME="$PIN3D"
export PLATFORM_HOME="$PIN3D/platforms"
export WORK_HOME="$RUN_DIR/native_work"
export OPENROAD_EXE YOSYS_EXE
export M05_RUN_DIR="$RUN_DIR"
export M05_TCL="$BACKEND_DIR/equiv_check_write.tcl"

run_export() {
  local tag="$1"
  local odb="$2"
  export M05_INPUT_ODB="$odb"
  export M05_OUTPUT_VERILOG="$RUN_DIR/$tag.v"
  export M05_METADATA="$RUN_DIR/${tag}_metadata.tsv"
  export M05_LIBRARIES="$RUN_DIR/${tag}_libraries.list"
  set +e
  make --no-print-directory \
    -C "$PIN3D" \
    -f Makefile \
    -f "$BACKEND_DIR/equiv_check.mk" \
    DESIGN_CONFIG="$DESIGN_CONFIG" \
    M05_RUN_DIR="$RUN_DIR" \
    M05_TCL="$M05_TCL" \
    NUM_CORES="$THREADS" \
    OPENROAD_EXE="$OPENROAD_EXE" \
    agenticeco-taiwei-equiv-check-export 2>&1 | tee "$RUN_DIR/${tag}_openroad.log"
  local rc=${PIPESTATUS[0]}
  set -e
  return "$rc"
}

set +e
run_export baseline "$BASELINE_ODB"
BASELINE_RC=$?
run_export candidate "$CANDIDATE_ODB"
CANDIDATE_RC=$?
set -e

EQY_RC=99
if [[ "$BASELINE_RC" -eq 0 && "$CANDIDATE_RC" -eq 0 ]]; then
  python3 "$BACKEND_DIR/finalize_equiv_check.py" write-eqy --run-dir "$RUN_DIR"
  set +e
  PATH="$(dirname "$YOSYS_EXE"):$PATH" \
    "$EQY_EXE" -d "$RUN_DIR/eqy_output" --jobs "$THREADS" \
    "$RUN_DIR/equivalence.eqy" 2>&1 | tee "$RUN_DIR/eqy.log"
  EQY_RC=${PIPESTATUS[0]}
  set -e
fi

set +e
python3 "$BACKEND_DIR/finalize_equiv_check.py" finalize \
  --run-dir "$RUN_DIR" \
  --baseline-odb "$BASELINE_ODB" \
  --candidate-odb "$CANDIDATE_ODB" \
  --design-config "$DESIGN_CONFIG" \
  --baseline-export-rc "$BASELINE_RC" \
  --candidate-export-rc "$CANDIDATE_RC" \
  --eqy-rc "$EQY_RC" \
  --openroad-version "$OPENROAD_VERSION" \
  --eqy-version "$EQY_VERSION" \
  --yosys-version "$YOSYS_VERSION"
FINAL_RC=$?
set -e

printf 'AgenticECO TaiWei equivalence-check run: %s\n' "$RUN_DIR"
exit "$FINAL_RC"
