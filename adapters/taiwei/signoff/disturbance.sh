#!/usr/bin/env bash
# ============================================================================
# PINNED TOOL: disturbance.sh   (bookkeeping / gate tool — NOT a budgeted
#                                     agent tool call; it is a ledger/gate)
# ----------------------------------------------------------------------------
# Canonical per-net routing-geometry disturbance ledger of an arm's routed
# output vs the episode's frozen baseline routed.def. Thin wrapper around the
# FROZEN, UNMODIFIED adapters/taiwei/eco_route/def_net_geometry.py (the
# geometry hashing = the science) that additionally emits the two headline
# counts every arm reports: disturbed_nets and clock_nets_touched.  The
# hashing tool is not rewritten, only orchestrated.
#
# USAGE:
#   adapters/taiwei/signoff/disturbance.sh <BASELINE_DEF> <AFTER_DEF> <OUTDIR>
#     BASELINE_DEF = episode checkpoint/routed.def (frozen baseline)
#     AFTER_DEF    = arm's round_N/route/routed.def (result geometry)
#
# OUTPUTS in OUTDIR:
#   disturbance_ledger.tsv    per-net: name  before_status  after_status  class
#   disturbance_summary.json  def_net_geometry counts + disturbance_rate
#   disturbance_counts.json   {disturbed_nets, total_nets, clock_nets_touched,
#                              clock_nets_touched_names, clock_net_set_size}
#   -> also printed to stdout as one JSON line.
# disturbed_nets = geom_changed + became_unrouted + newly_routed
#                  + only_in_after + only_in_before  (any non-preserved net).
# clock_nets_touched = baseline USE-CLOCK nets whose class != geom_unchanged.
# ============================================================================
set -euo pipefail
BASELINE_DEF="$1"; AFTER_DEF="$2"; OUTDIR="$3"
ECOROUTE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../eco_route" && pwd)"
GEOM="${ECOROUTE}/def_net_geometry.py"
for f in "$BASELINE_DEF" "$AFTER_DEF" "$GEOM"; do
  [[ -f "$f" ]] || { echo "missing input: $f" >&2; exit 2; }
done
mkdir -p "$OUTDIR"
LEDGER="${OUTDIR}/disturbance_ledger.tsv"
SUMMARY="${OUTDIR}/disturbance_summary.json"
COUNTS="${OUTDIR}/disturbance_counts.json"

# 1) frozen geometry-hash ledger (create-new; refuse to clobber)
python3 "$GEOM" diff --before "$BASELINE_DEF" --after "$AFTER_DEF" \
  --out-ledger "$LEDGER" --out-summary "$SUMMARY"

# 2) headline counts + clock-net accounting
python3 - "$BASELINE_DEF" "$LEDGER" "$SUMMARY" "$COUNTS" <<'PY'
import json, re, sys
baseline_def, ledger, summary, out = sys.argv[1:5]

NET_HEADER_RE = re.compile(r"^\s*-\s+(\S+)")
def def_clock_nets(path):
    clk, in_nets, rec = set(), False, []
    def flush():
        if not rec: return
        name = NET_HEADER_RE.match(rec[0]).group(1)
        if "USE CLOCK" in " ".join(x.strip() for x in rec):
            clk.add(name)
    with open(path) as fh:
        for line in fh:
            s = line.strip()
            if not in_nets:
                if re.match(r"^NETS\s+\d+\s*;", s): in_nets = True
                continue
            if not rec:
                if s == "END NETS": in_nets = False; continue
                if NET_HEADER_RE.match(line):
                    rec.append(line)
                    if s.endswith(";"): flush(); rec.clear()
            else:
                rec.append(line)
                if s.endswith(";"): flush(); rec.clear()
    return clk

clk = def_clock_nets(baseline_def)
touched = []
with open(ledger) as fh:
    next(fh)
    for line in fh:
        p = line.rstrip("\n").split("\t")
        if len(p) < 4: continue
        name, cls = p[0], p[3]
        if name in clk and cls not in ("geom_unchanged", "only_in_before"):
            touched.append(name)
c = json.load(open(summary))["counts"]
disturbed = (c["geom_changed"] + c["became_unrouted"] + c["newly_routed"]
             + c["only_in_after"] + c["only_in_before"])
res = {"disturbed_nets": disturbed, "total_nets": c["total"],
       "clock_nets_touched": len(touched),
       "clock_nets_touched_names": touched,
       "clock_net_set_size": len(clk)}
with open(out, "w") as fh:
    json.dump(res, fh, indent=2); fh.write("\n")
print(json.dumps(res, sort_keys=True))
PY
