#!/usr/bin/env python3
"""Produce an eco-route probe DEF from a routed baseline DEF.

Text-surgery channel for the freeze mechanism: inside the regular NETS
section only,
  - victim nets lose their regular-wiring statement (become unrouted work
    for the router),
  - in --mode freeze every other net's `+ ROUTED` becomes `+ FIXED`
    (pinned DRT: FIXED nets are never ripped up, are skipped at write-back,
    and suppress ALL-ripup iterations),
  - in --mode soft non-victim nets keep `+ ROUTED` (rippable only when in
    violation),
  - in --mode noop the DEF is copied through unchanged.

SPECIALNETS and everything outside NETS...END NETS are preserved
byte-identically.  Output is create-new (O_EXCL); inputs are never touched.
"""

import argparse
import hashlib
import json
import os
import re
import sys

NET_HEADER_RE = re.compile(r"^\s*-\s+(\S+)")
WIRING_RE = re.compile(r"\+\s+(ROUTED|FIXED)\b")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def strip_wiring(record_lines):
    """Drop the regular-wiring statement from one net record.

    Returns (new_lines, had_wiring)."""
    text = "".join(record_lines)
    m = WIRING_RE.search(text)
    if m is None:
        return record_lines, False
    prefix = text[: m.start()].rstrip()
    # The wiring statement runs to the record terminator.
    if not prefix.endswith(";"):
        prefix += " ;"
    return [prefix + "\n"], True


def freeze_wiring(record_lines):
    """Rewrite the first `+ ROUTED` of one net record as `+ FIXED`."""
    out = []
    done = False
    for line in record_lines:
        if not done:
            m = WIRING_RE.search(line)
            if m is not None:
                if m.group(1) == "ROUTED":
                    line = line[: m.start()] + "+ FIXED" + line[m.end():]
                done = True
        out.append(line)
    return out, done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-def", required=True)
    ap.add_argument("--output-def", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--mode", required=True, choices=["noop", "soft", "freeze"])
    ap.add_argument("--victims", default="",
                    help="comma-separated net names to strip wiring from")
    ap.add_argument("--victim-insts", default="",
                    help="comma-separated instance names; every regular net "
                         "connecting to one of them becomes a victim")
    args = ap.parse_args()

    victims = [v for v in args.victims.split(",") if v]
    victim_insts = set(v for v in args.victim_insts.split(",") if v)
    if args.mode == "noop" and (victims or victim_insts):
        sys.exit("--mode noop takes no victims")
    if args.mode in ("soft", "freeze") and not (victims or victim_insts):
        sys.exit(f"--mode {args.mode} requires victims or victim insts")

    with open(args.input_def, "r") as fh:
        lines = fh.readlines()

    # Resolve --victim-insts to net names with a first pass over the NETS
    # section: a net record's connection list is everything before its
    # wiring statement, holding `( <inst> <pin> )` groups.
    if victim_insts:
        conn_re = re.compile(r"\(\s*(\S+)\s+\S+\s*\)")
        in_nets = False
        record = []
        found_insts = set()

        def scan_record(rec):
            text = " ".join(x.strip() for x in rec)
            m = WIRING_RE.search(text)
            head = text[: m.start()] if m else text
            name = NET_HEADER_RE.match(rec[0]).group(1)
            for conn in conn_re.finditer(head):
                if conn.group(1) in victim_insts:
                    found_insts.add(conn.group(1))
                    if name not in victims:
                        victims.append(name)

        for line in lines:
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
                        scan_record(record)
                        record = []
            else:
                record.append(line)
                if stripped.endswith(";"):
                    scan_record(record)
                    record = []
        missing_insts = victim_insts - found_insts
        if missing_insts:
            sys.exit(f"victim insts not found on any regular net: "
                     f"{sorted(missing_insts)}")

    out_lines = []
    stats = {"nets_seen": 0, "victims_stripped": 0,
             "victims_already_unrouted": 0, "nets_frozen": 0,
             "nets_left_routed": 0, "nets_without_wiring": 0}
    victim_set = set(victims)
    seen_victims = set()

    in_nets = False
    record = []

    def flush_record():
        nonlocal record
        if not record:
            return
        stats["nets_seen"] += 1
        name = NET_HEADER_RE.match(record[0]).group(1)
        if name in victim_set:
            new_rec, had = strip_wiring(record)
            seen_victims.add(name)
            if had:
                stats["victims_stripped"] += 1
            else:
                stats["victims_already_unrouted"] += 1
            out_lines.extend(new_rec)
        elif args.mode == "freeze":
            new_rec, had = freeze_wiring(record)
            if had:
                stats["nets_frozen"] += 1
            else:
                stats["nets_without_wiring"] += 1
            out_lines.extend(new_rec)
        else:
            if WIRING_RE.search("".join(record)):
                stats["nets_left_routed"] += 1
            else:
                stats["nets_without_wiring"] += 1
            out_lines.extend(record)
        record = []

    for line in lines:
        stripped = line.strip()
        if not in_nets:
            out_lines.append(line)
            if re.match(r"^NETS\s+\d+\s*;", stripped):
                in_nets = True
            continue
        if stripped == "END NETS" and not record:
            in_nets = False
            out_lines.append(line)
            continue
        if args.mode == "noop":
            out_lines.append(line)
            continue
        if not record:
            if NET_HEADER_RE.match(line):
                record.append(line)
                if stripped.endswith(";"):
                    flush_record()
            else:
                if stripped == "END NETS":
                    in_nets = False
                out_lines.append(line)
        else:
            record.append(line)
            if stripped.endswith(";"):
                flush_record()

    if record:
        sys.exit("unterminated net record at end of NETS section")
    missing = victim_set - seen_victims
    if missing:
        sys.exit(f"victim nets not found in NETS section: {sorted(missing)}")

    fd = os.open(args.output_def, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w") as fh:
        fh.writelines(out_lines)

    manifest = {
        "tool": "make_probe_def.py",
        "mode": args.mode,
        "victims": victims,
        "victim_insts": sorted(victim_insts),
        "input_def": os.path.abspath(args.input_def),
        "input_def_sha256": sha256_file(args.input_def),
        "output_def": os.path.abspath(args.output_def),
        "output_def_sha256": sha256_file(args.output_def),
        "stats": stats,
    }
    fd = os.open(args.manifest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    main()
