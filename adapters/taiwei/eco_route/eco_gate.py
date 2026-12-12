#!/usr/bin/env python3
"""Per-round eco_route gate: compose ledger + manifest + DRC delta.

Pass requires all three:
  1. every victim net is routed in the output,
  2. every frozen (non-victim) net kept FIXED status and identical
     canonical geometry — except nets that carried no wiring in the
     input (before UNROUTED): those have nothing to freeze and are
     preserved iff they stay UNROUTED with unchanged (empty) geometry,
  3. the DRC delta gate reported zero new violations.

Exit 0 on pass.  Exit 3 when the only failure is new DRC violations that
name frozen signal nets — the runner may escalate those nets into the
reroute set.  Exit 4 on any non-escalatable failure (fail closed).
"""

import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--drc-summary", required=True)
    ap.add_argument("--out-gate", required=True)
    args = ap.parse_args()

    with open(args.manifest) as fh:
        manifest = json.load(fh)
    victims = set(manifest["victims"])

    with open(args.drc_summary) as fh:
        drc = json.load(fh)

    rows = {}
    with open(args.ledger) as fh:
        header = fh.readline().rstrip("\n").split("\t")
        assert header == ["net", "before_status", "after_status", "class"]
        for line in fh:
            name, before, after, cls = line.rstrip("\n").split("\t")
            rows[name] = (before, after, cls)

    victim_unrouted = sorted(
        v for v in victims
        if v not in rows or rows[v][1] in ("UNROUTED", "-"))
    # A frozen net that had wiring must come back FIXED and unchanged.
    # A net with no input wiring (before UNROUTED) has nothing to freeze:
    # it is preserved iff it stays UNROUTED (an appearing route would be
    # class newly_routed and fail the geom_unchanged check).
    frozen_disturbed = sorted(
        n for n, (before, after, cls) in rows.items()
        if n not in victims
        and (cls != "geom_unchanged"
             or (after != "FIXED" and before != "UNROUTED")))

    escalation = sorted(
        set(drc.get("new_violation_signal_nets", [])) - victims)

    checks = {
        "victims_total": len(victims),
        "victims_unrouted": victim_unrouted,
        "frozen_total": len(rows) - len(victims & set(rows)),
        "frozen_disturbed": frozen_disturbed,
        "drc_gate_pass": bool(drc["gate_pass"]),
        "drc_new_total": drc["new_total"],
        "escalation_candidates": escalation,
    }
    gate_pass = (not victim_unrouted and not frozen_disturbed
                 and checks["drc_gate_pass"])
    if gate_pass:
        verdict, rc = "PASS", 0
    elif (not victim_unrouted and not frozen_disturbed
          and not checks["drc_gate_pass"] and escalation):
        verdict, rc = "FAIL_ESCALATE", 3
    else:
        verdict, rc = "FAIL_CLOSED", 4
    checks["verdict"] = verdict

    fd = os.open(args.out_gate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w") as fh:
        json.dump(checks, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(json.dumps({"verdict": verdict,
                      "escalation_candidates": escalation}, sort_keys=True))
    sys.exit(rc)


if __name__ == "__main__":
    main()
