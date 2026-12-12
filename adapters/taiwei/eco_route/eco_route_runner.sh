#!/usr/bin/env bash
# AgenticECO eco_route: minimal-disturbance ECO routing with escalation.
#
# Round protocol (two rings only — frozen or rerouted, no soft middle):
#   1. flip the post-edit DEF: reroute set unrouted, frozen world FIXED;
#   2. stock OpenROAD pass (GRT builds guides only for unrouted nets,
#      DRT never rips FIXED nets and skips them at write-back);
#   3. gates: victims routed + frozen geometry byte-stable + DRC delta 0
#      versus the supplied baseline report;
#   4. on new violations naming frozen signal nets, promote those nets
#      into the reroute set and rerun (bounded by --max-rounds).
# The engine is stock; TaiWei sources are read-only; every output lands in
# a fresh timestamped run directory.
set -euo pipefail

ECOROUTE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "${ECOROUTE_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${BACKEND_DIR}/../.." && pwd)"
TAIWEI_ROOT="${TAIWEI_ROOT:-$(cd "$(dirname "$0")/../../../third_party/TaiWei" && pwd)}"
PIN3D="${TAIWEI_ROOT}/TaiWei-Pin-3D"
RUN_ROOT="${REPO_ROOT}/workspace/taiwei_runs"
DESIGN_CONFIG="${PIN3D}/designs/asap7_nangate45_3D/gcd/config.mk"
INPUT_DEF=""
INPUT_ODB=""
INPUT_SDC=""
BASELINE_DRC=""
VICTIMS=""
VICTIM_INSTS=""
LABEL="ecoroute"
THREADS="${NUM_CORES:-8}"
MAX_ROUNDS=3
ORIGINAL_ARGS=("$@")

usage() {
  printf '%s\n' "Usage: $0 (--def FILE | --odb FILE) --sdc FILE --baseline-drc FILE (--victim-insts i1,i2 | --victims n1,n2) [--label NAME] [--threads N] [--max-rounds N] [--run-root DIR] [--design-config FILE]"
}

while (($#)); do
  case "$1" in
    --def) INPUT_DEF="$2"; shift 2 ;;
    --odb) INPUT_ODB="$2"; shift 2 ;;
    --sdc) INPUT_SDC="$2"; shift 2 ;;
    --baseline-drc) BASELINE_DRC="$2"; shift 2 ;;
    --victims) VICTIMS="$2"; shift 2 ;;
    --victim-insts) VICTIM_INSTS="$2"; shift 2 ;;
    --label) LABEL="$2"; shift 2 ;;
    --threads) THREADS="$2"; shift 2 ;;
    --max-rounds) MAX_ROUNDS="$2"; shift 2 ;;
    --run-root) RUN_ROOT="$2"; shift 2 ;;
    --design-config) DESIGN_CONFIG="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'Unknown argument: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "${INPUT_DEF}" && -z "${INPUT_ODB}" ]] || [[ -z "${INPUT_SDC}" || -z "${BASELINE_DRC}" ]]; then
  usage >&2
  exit 2
fi
if [[ -n "${INPUT_DEF}" && -n "${INPUT_ODB}" ]]; then
  printf 'Give either --def or --odb, not both\n' >&2
  exit 2
fi
if [[ -z "${VICTIMS}" && -z "${VICTIM_INSTS}" ]]; then
  usage >&2
  exit 2
fi
if [[ "${MAX_ROUNDS}" =~ ^[1-9][0-9]*$ && "${MAX_ROUNDS}" -gt 3 ]]; then
  echo "[eco_route] WARNING: --max-rounds ${MAX_ROUNDS} exceeds the contract bound (k <= 3) used in the paper" >&2
fi
if [[ ! "${THREADS}" =~ ^[1-9][0-9]*$ || ! "${MAX_ROUNDS}" =~ ^[1-9][0-9]*$ ]]; then
  printf 'Invalid --threads or --max-rounds\n' >&2
  exit 2
fi

if [[ -n "${INPUT_DEF}" ]]; then
  INPUT_DEF="$(realpath "${INPUT_DEF}")"
fi
if [[ -n "${INPUT_ODB}" ]]; then
  INPUT_ODB="$(realpath "${INPUT_ODB}")"
fi
INPUT_SDC="$(realpath "${INPUT_SDC}")"
BASELINE_DRC="$(realpath "${BASELINE_DRC}")"
DESIGN_CONFIG="$(realpath "${DESIGN_CONFIG}")"
RUN_ROOT="$(realpath -m "${RUN_ROOT}")"
LABEL="$(printf '%s' "${LABEL}" | tr -cs 'A-Za-z0-9._-' '_')"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)-$$"
if [[ -n "${ECOR_FROZEN_RUN_DIR:-}" ]]; then
  RUN_DIR="$(realpath "${ECOR_FROZEN_RUN_DIR}")"
else
  RUN_DIR="${RUN_ROOT}/${STAMP}-${LABEL}"
fi

if [[ -z "${ECOR_FROZEN_RUN_DIR:-}" ]]; then
  mkdir -p "${RUN_ROOT}"
  mkdir "${RUN_DIR}"
  mkdir "${RUN_DIR}/frozen_sources"
  for f in eco_route_runner.sh eco_route_runner.mk eco_route.tcl \
           odb_to_def.tcl \
           make_probe_def.py def_net_geometry.py drc_delta.py eco_gate.py; do
    cp "${ECOROUTE_DIR}/${f}" "${RUN_DIR}/frozen_sources/${f}"
  done
  exec env ECOR_FROZEN_RUN_DIR="${RUN_DIR}" \
    bash "${RUN_DIR}/frozen_sources/eco_route_runner.sh" "${ORIGINAL_ARGS[@]}"
fi
FROZEN="${RUN_DIR}/frozen_sources"

unset LD_LIBRARY_PATH
export PYTHONNOUSERSITE=1
export USE_FLOW=openroad
export FLOW_HOME="${PIN3D}"
export PLATFORM_HOME="${PIN3D}/platforms"
export WORK_HOME="${RUN_DIR}/native_work"
export NUM_CORES="${THREADS}"
OPENROAD_EXE="${OPENROAD_EXE:-${TAIWEI_ROOT}/ORFS-Research/tools/install/OpenROAD/bin/openroad}"
export OPENROAD_EXE
OPENROAD_VERSION="$(${OPENROAD_EXE} -version 2>&1 | head -n 1)"

if [[ -n "${INPUT_ODB}" ]]; then
  mkdir "${RUN_DIR}/odb2def"
  export ECOR_INPUT_ODB="${INPUT_ODB}"
  export ECOR_INPUT_SDC="${INPUT_SDC}"
  export ECOR_OUT_DEF="${RUN_DIR}/odb2def/input.def"
  export ECOR_ODB2DEF_DIR="${RUN_DIR}/odb2def"
  export ECOR_ODB2DEF_TCL="${FROZEN}/odb_to_def.tcl"
  make --no-print-directory -C "${PIN3D}" -f Makefile -f "${FROZEN}/eco_route_runner.mk" \
    USE_FLOW=openroad \
    DESIGN_CONFIG="${DESIGN_CONFIG}" \
    ECOR_ODB2DEF_DIR="${ECOR_ODB2DEF_DIR}" \
    ECOR_ODB2DEF_TCL="${ECOR_ODB2DEF_TCL}" \
    NUM_CORES="${THREADS}" \
    OPENROAD_EXE="${OPENROAD_EXE}" \
    agenticeco-taiwei-ecoroute-odb2def 2>&1 | tee "${RUN_DIR}/odb2def/openroad.log"
  INPUT_DEF="${ECOR_OUT_DEF}"
fi

{
  printf 'run_dir=%s\n' "${RUN_DIR}"
  printf 'victims=%s\n' "${VICTIMS}"
  printf 'victim_insts=%s\n' "${VICTIM_INSTS}"
  printf 'max_rounds=%s\n' "${MAX_ROUNDS}"
  if [[ -n "${INPUT_ODB}" ]]; then
    printf 'input_odb=%s\n' "${INPUT_ODB}"
    printf 'input_odb_sha256=%s\n' "$(sha256sum "${INPUT_ODB}" | awk '{print $1}')"
  fi
  printf 'input_def=%s\n' "${INPUT_DEF}"
  printf 'input_def_sha256=%s\n' "$(sha256sum "${INPUT_DEF}" | awk '{print $1}')"
  printf 'input_sdc=%s\n' "${INPUT_SDC}"
  printf 'input_sdc_sha256=%s\n' "$(sha256sum "${INPUT_SDC}" | awk '{print $1}')"
  printf 'baseline_drc=%s\n' "${BASELINE_DRC}"
  printf 'baseline_drc_sha256=%s\n' "$(sha256sum "${BASELINE_DRC}" | awk '{print $1}')"
  printf 'design_config=%s\n' "${DESIGN_CONFIG}"
  printf 'openroad=%s\n' "${OPENROAD_VERSION}"
  printf 'threads=%s\n' "${THREADS}"
} | tee "${RUN_DIR}/request.txt"

EXTRA_VICTIMS="${VICTIMS}"
FINAL_VERDICT="NOT_RUN"
FINAL_ROUND=0
ROUND=1
while (( ROUND <= MAX_ROUNDS )); do
  RD="${RUN_DIR}/round_${ROUND}"
  mkdir "${RD}"
  mkdir "${RD}/route"

  python3 "${FROZEN}/make_probe_def.py" \
    --input-def "${INPUT_DEF}" \
    --output-def "${RD}/eco.def" \
    --manifest "${RD}/manifest.json" \
    --mode freeze \
    --victims "${EXTRA_VICTIMS}" \
    --victim-insts "${VICTIM_INSTS}" \
    | tee "${RD}/make_def.txt"

  export ECOR_INPUT_DEF="${RD}/eco.def"
  export ECOR_INPUT_SDC="${INPUT_SDC}"
  export ECOR_ROUTE_DIR="${RD}/route"
  export ECOR_ROUTE_TCL="${FROZEN}/eco_route.tcl"

  ROUTE_START="$(date +%s)"
  set +e
  make --no-print-directory -C "${PIN3D}" -f Makefile -f "${FROZEN}/eco_route_runner.mk" \
    USE_FLOW=openroad \
    DESIGN_CONFIG="${DESIGN_CONFIG}" \
    ECOR_ROUTE_DIR="${ECOR_ROUTE_DIR}" \
    ECOR_ROUTE_TCL="${ECOR_ROUTE_TCL}" \
    NUM_CORES="${THREADS}" \
    OPENROAD_EXE="${OPENROAD_EXE}" \
    agenticeco-taiwei-ecoroute 2>&1 | tee "${RD}/route/openroad.log"
  ROUTE_RC=${PIPESTATUS[0]}
  set -e
  ROUTE_END="$(date +%s)"
  printf 'route_return_code=%s\nroute_wall_seconds=%s\n' \
    "${ROUTE_RC}" "$((ROUTE_END - ROUTE_START))" | tee "${RD}/route/STATUS"
  if [[ "${ROUTE_RC}" -ne 0 ]]; then
    FINAL_VERDICT="ROUTE_ERROR"
    FINAL_ROUND="${ROUND}"
    break
  fi

  python3 "${FROZEN}/def_net_geometry.py" diff \
    --before "${INPUT_DEF}" \
    --after "${RD}/route/routed.def" \
    --out-ledger "${RD}/disturbance_ledger.tsv" \
    --out-summary "${RD}/disturbance_summary.json" \
    | tee "${RD}/ledger_counts.txt"

  set +e
  python3 "${FROZEN}/drc_delta.py" \
    --baseline "${BASELINE_DRC}" \
    --after "${RD}/route/route_drc.rpt" \
    --out-summary "${RD}/drc_delta.json" \
    | tee "${RD}/drc_delta.txt"
  set -e

  set +e
  python3 "${FROZEN}/eco_gate.py" \
    --ledger "${RD}/disturbance_ledger.tsv" \
    --manifest "${RD}/manifest.json" \
    --drc-summary "${RD}/drc_delta.json" \
    --out-gate "${RD}/gate.json" \
    | tee "${RD}/gate.txt"
  GATE_RC=${PIPESTATUS[0]}
  set -e

  FINAL_ROUND="${ROUND}"
  if [[ "${GATE_RC}" -eq 0 ]]; then
    FINAL_VERDICT="PASS"
    break
  elif [[ "${GATE_RC}" -eq 3 ]]; then
    ESCALATED="$(python3 -c "
import json
gate = json.load(open('${RD}/gate.json'))
print(','.join(gate['escalation_candidates']))
")"
    printf 'round %s escalates nets: %s\n' "${ROUND}" "${ESCALATED}" \
      | tee "${RD}/escalation.txt"
    if [[ -z "${EXTRA_VICTIMS}" ]]; then
      EXTRA_VICTIMS="${ESCALATED}"
    else
      EXTRA_VICTIMS="${EXTRA_VICTIMS},${ESCALATED}"
    fi
    FINAL_VERDICT="ESCALATION_EXHAUSTED"
    ROUND=$((ROUND + 1))
  else
    FINAL_VERDICT="FAIL_CLOSED"
    break
  fi
done

RESULT="${RUN_DIR}/eco_route_result.json"
python3 - "$RESULT" <<PYEOF
import json, os, sys, hashlib

run_dir = "${RUN_DIR}"
verdict = "${FINAL_VERDICT}"
final_round = int("${FINAL_ROUND}")
rounds = []
for i in range(1, final_round + 1):
    rd = os.path.join(run_dir, f"round_{i}")
    entry = {"round": i}
    for name, key in (("manifest.json", "manifest"),
                      ("disturbance_summary.json", "disturbance"),
                      ("drc_delta.json", "drc_delta"),
                      ("gate.json", "gate")):
        p = os.path.join(rd, name)
        if os.path.exists(p):
            entry[key] = json.load(open(p))
    p = os.path.join(rd, "route", "route_metrics.tsv")
    if os.path.exists(p):
        entry["route_metrics"] = dict(
            line.rstrip("\n").split("\t", 1) for line in open(p))
    p = os.path.join(rd, "route", "routed.def")
    if os.path.exists(p):
        entry["routed_def_sha256"] = hashlib.sha256(
            open(p, "rb").read()).hexdigest()
    rounds.append(entry)

result = {
    "tool": "eco_route_runner.sh",
    "verdict": verdict,
    "final_round": final_round,
    "max_rounds": int("${MAX_ROUNDS}"),
    "rounds": rounds,
    "request": dict(line.rstrip("\n").split("=", 1)
                    for line in open(os.path.join(run_dir, "request.txt"))),
    "accepted_eco": False,
    "acceptance_note": ("eco_route provides routing + disturbance + DRC-delta "
                        "evidence only; STA/power/EQY acceptance is a "
                        "separate downstream gate"),
}
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
with os.fdopen(fd, "w") as fh:
    json.dump(result, fh, indent=2, sort_keys=True)
    fh.write("\n")
PYEOF

{
  printf 'verdict=%s\n' "${FINAL_VERDICT}"
  printf 'final_round=%s\n' "${FINAL_ROUND}"
  printf 'result_json_sha256=%s\n' "$(sha256sum "${RESULT}" | awk '{print $1}')"
} | tee "${RUN_DIR}/STATUS"

printf 'AgenticECO eco_route run: %s\n' "${RUN_DIR}"
[[ "${FINAL_VERDICT}" == "PASS" ]]
