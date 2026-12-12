#!/usr/bin/env python3
"""Disturbance ledger core: canonical per-net routing geometry from DEF.

`hash` prints one line per regular net: name, wiring status, geometry hash.
`diff` compares two DEFs net-by-net and writes a ledger TSV plus a summary
JSON.  Geometry canonicalization deliberately ignores the ROUTED/FIXED
status keyword and chunk order (the DRT write-back re-encodes wires it
touched, which may reorder identical geometry), so `geom_changed` means the
physical shapes differ, not that the bytes differ.

Read-only on inputs; outputs are create-new (O_EXCL).
"""

import argparse
import hashlib
import json
import os
import re
import sys

NET_HEADER_RE = re.compile(r"^\s*-\s+(\S+)")
WIRING_SPLIT_RE = re.compile(r"\+\s+(?:ROUTED|FIXED)\b|\bNEW\b")
WIRING_RE = re.compile(r"\+\s+(ROUTED|FIXED)\b")


def parse_nets(path):
    """Return {net_name: {"status": str, "geom": str, "chunks": int}}."""
    nets = {}
    in_nets = False
    record = []

    def flush():
        nonlocal record
        if not record:
            return
        text = " ".join(x.strip() for x in record)
        name = NET_HEADER_RE.match(record[0]).group(1)
        m = WIRING_RE.search(text)
        if m is None:
            nets[name] = {"status": "UNROUTED", "geom": "-", "chunks": 0}
        else:
            status = m.group(1)
            wiring = text[m.start():].rstrip(" ;")
            chunks = [re.sub(r"\s+", " ", c).strip()
                      for c in WIRING_SPLIT_RE.split(wiring)]
            chunks = sorted(c for c in chunks if c)
            geom = hashlib.sha256("\n".join(chunks).encode()).hexdigest()
            nets[name] = {"status": status, "geom": geom,
                          "chunks": len(chunks)}
        record = []

    with open(path, "r") as fh:
        for line in fh:
            stripped = line.strip()
            if not in_nets:
                if re.match(r"^NETS\s+\d+\s*;", stripped):
                    in_nets = True
                continue
            if not record:
                if stripped == "END NETS":
                    in_nets = False
                    continue
                if NET_HEADER_RE.match(line):
                    record.append(line)
                    if stripped.endswith(";"):
                        flush()
            else:
                record.append(line)
                if stripped.endswith(";"):
                    flush()
    if record:
        sys.exit(f"unterminated net record in {path}")
    return nets


def write_excl(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)


def cmd_hash(args):
    nets = parse_nets(args.def_file)
    for name in sorted(nets):
        rec = nets[name]
        print(f"{name}\t{rec['status']}\t{rec['geom']}\t{rec['chunks']}")


def cmd_diff(args):
    before = parse_nets(args.before)
    after = parse_nets(args.after)
    rows = []
    counts = {"total": 0, "geom_unchanged": 0, "geom_changed": 0,
              "newly_routed": 0, "became_unrouted": 0,
              "only_in_before": 0, "only_in_after": 0,
              "frozen_preserved": 0, "frozen_geom_changed": 0}
    for name in sorted(set(before) | set(after)):
        b = before.get(name)
        a = after.get(name)
        if b is None:
            cls = "only_in_after"
        elif a is None:
            cls = "only_in_before"
        elif b["status"] == "UNROUTED" and a["status"] != "UNROUTED":
            cls = "newly_routed"
        elif b["status"] != "UNROUTED" and a["status"] == "UNROUTED":
            cls = "became_unrouted"
        elif b["geom"] == a["geom"]:
            cls = "geom_unchanged"
        else:
            cls = "geom_changed"
        counts["total"] += 1
        counts[cls] += 1
        if b is not None and b["status"] == "FIXED" and a is not None:
            if b["geom"] == a["geom"]:
                counts["frozen_preserved"] += 1
            else:
                counts["frozen_geom_changed"] += 1
        rows.append("\t".join([
            name,
            b["status"] if b else "-",
            a["status"] if a else "-",
            cls,
        ]))
    header = "net\tbefore_status\tafter_status\tclass"
    write_excl(args.out_ledger, header + "\n" + "\n".join(rows) + "\n")
    summary = {
        "before_def": os.path.abspath(args.before),
        "after_def": os.path.abspath(args.after),
        "counts": counts,
        "disturbance_rate": (
            round((counts["geom_changed"] + counts["became_unrouted"])
                  / counts["total"], 6) if counts["total"] else None),
    }
    write_excl(args.out_summary, json.dumps(summary, indent=2,
                                            sort_keys=True) + "\n")
    print(json.dumps(counts, sort_keys=True))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("hash")
    h.add_argument("def_file")
    h.set_defaults(func=cmd_hash)
    d = sub.add_parser("diff")
    d.add_argument("--before", required=True)
    d.add_argument("--after", required=True)
    d.add_argument("--out-ledger", required=True)
    d.add_argument("--out-summary", required=True)
    d.set_defaults(func=cmd_diff)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
