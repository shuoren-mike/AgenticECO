#!/usr/bin/env python3
"""DRC-delta gate for eco_route: compare two OpenROAD route_drc.rpt files.

ECO-route semantics match commercial ecoRoute: the wrapper must not CREATE
violations; pre-existing baseline violations are out of scope (their
geometry is untouched by construction, which the disturbance ledger proves
separately).  A violation record is keyed by (type, sorted srcs, bbox,
layer); `new` = present in after but not baseline, `resolved` = the
opposite.  Exit code 0 iff there are no new violations, 3 otherwise, so the
runner can branch.  Outputs are create-new (O_EXCL).
"""

import argparse
import json
import os
import re
import sys
from collections import Counter

TYPE_RE = re.compile(r"^violation type:\s*(.+?)\s*$")
SRCS_RE = re.compile(r"^\s*srcs:\s*(.+?)\s*$")
BBOX_RE = re.compile(
    r"^\s*bbox\s*=\s*(\(.+?\))\s*-\s*(\(.+?\))\s*on\s+Layer\s+(\S+)")


def parse_report(path):
    """Return Counter of canonical violation records."""
    records = Counter()
    cur_type = None
    cur_srcs = None
    with open(path, "r") as fh:
        for line in fh:
            m = TYPE_RE.match(line.strip())
            if m:
                cur_type = m.group(1)
                cur_srcs = ()
                continue
            m = SRCS_RE.match(line)
            if m:
                cur_srcs = tuple(sorted(m.group(1).split()))
                continue
            m = BBOX_RE.match(line)
            if m:
                if cur_type is None:
                    sys.exit(f"bbox line before violation type in {path}")
                key = (cur_type, cur_srcs,
                       m.group(1), m.group(2), m.group(3))
                records[key] += 1
    return records


# Clock nets are NEVER admitted to escalation (method invariant: the
# reroute set may grow by implicated *signal* nets only).  Names matching
# this pattern, and any names passed via ECOR_CLOCK_NETS (comma-separated),
# are excluded before escalation candidates are emitted.
CLOCK_NET_RE = re.compile(r"(^|/)(clk|clock)([_0-9]|$)", re.IGNORECASE)


def _is_clock_net(name, extra_clock_nets=()):
    return bool(CLOCK_NET_RE.search(name)) or name in extra_clock_nets


def signal_nets(keys, extra_clock_nets=()):
    """Signal-net names referenced by violation srcs (for escalation).

    Clock nets are filtered out unconditionally; escalation can only admit
    signal nets, per the actuator contract.
    """
    nets = set()
    for key in keys:
        for src in key[1]:
            if src.startswith("net:"):
                name = src[len("net:"):]
                if not _is_clock_net(name, extra_clock_nets):
                    nets.add(name)
    return sorted(nets)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--out-summary", required=True)
    args = ap.parse_args()

    base = parse_report(args.baseline)
    after = parse_report(args.after)
    new = after - base
    resolved = base - after

    def expand(counter):
        out = []
        for key, n in sorted(counter.items()):
            out.append({"type": key[0], "srcs": list(key[1]),
                        "bbox": f"{key[2]} - {key[3]}", "layer": key[4],
                        "count": n})
        return out

    summary = {
        "baseline_report": os.path.abspath(args.baseline),
        "after_report": os.path.abspath(args.after),
        "baseline_total": sum(base.values()),
        "after_total": sum(after.values()),
        "new_total": sum(new.values()),
        "resolved_total": sum(resolved.values()),
        "new_violations": expand(new),
        "resolved_violations": expand(resolved),
        "new_violation_signal_nets": signal_nets(
            new.keys(),
            extra_clock_nets=tuple(
                n for n in os.environ.get("ECOR_CLOCK_NETS", "").split(",") if n)),
        "gate_pass": sum(new.values()) == 0,
        "semantics_note": (
            "resolved here means absent from the after-report; frozen "
            "geometry is byte-stable (see disturbance ledger), so the "
            "delta is attributable to the reroute set"),
    }
    fd = os.open(args.out_summary, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                 0o644)
    with os.fdopen(fd, "w") as fh:
        json.dump(summary, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(json.dumps({k: summary[k] for k in
                      ("baseline_total", "after_total", "new_total",
                       "resolved_total", "gate_pass")}, sort_keys=True))
    sys.exit(0 if summary["gate_pass"] else 3)


if __name__ == "__main__":
    main()
