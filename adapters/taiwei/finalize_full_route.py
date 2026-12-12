#!/usr/bin/env python3
"""Build a typed, auditable full-reroute manifest from real TaiWei/OpenROAD artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scalar(value: str):
    if value == "NA":
        return None
    if value in {"true", "false"}:
        return value == "true"
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def key_values(path: Path) -> dict:
    values = {}
    if not path.is_file():
        return values
    for raw in path.read_text(errors="replace").splitlines():
        if "\t" in raw:
            key, value = raw.split("\t", 1)
        elif "=" in raw:
            key, value = raw.split("=", 1)
        else:
            continue
        values[key] = scalar(value)
    return values


def power(path: Path) -> dict | None:
    if not path.is_file():
        return None
    for line in path.read_text(errors="replace").splitlines():
        match = re.match(
            r"^Total\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+"
            r"([0-9.eE+-]+)\s+([0-9.eE+-]+)",
            line,
        )
        if match:
            internal, switching, leakage, total = map(float, match.groups())
            return {
                "internal_w": internal,
                "switching_w": switching,
                "leakage_w": leakage,
                "total_w": total,
            }
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    run_dir = args.run_dir.resolve()
    route_dir = run_dir / "route"
    final_dir = run_dir / "final"
    request = key_values(run_dir / "request.txt")
    route_status = key_values(route_dir / "STATUS")
    final_status = key_values(final_dir / "STATUS")
    route = key_values(route_dir / "route_metrics.tsv")
    final = key_values(final_dir / "final_metrics.tsv")
    classification = key_values(run_dir / "classification.txt")
    final["power"] = power(final_dir / "power.rpt")

    output_files = {}
    for name, path in {
        "routed_odb": route_dir / "routed.odb",
        "routed_def": route_dir / "routed.def",
        "routed_v": route_dir / "routed.v",
        "routed_sdc": route_dir / "routed.sdc",
        "route_drc_report": route_dir / "route_drc.rpt",
        "final_odb": final_dir / "final.odb",
        "final_def": final_dir / "final.def",
        "extracted_spef": final_dir / "extracted.spef",
    }.items():
        output_files[name] = {
            "path": str(path) if path.exists() else None,
            "sha256": sha256(path),
        }

    manifest = {
        "schema": "agenticeco.taiwei.m1.v1",
        "claim_scope": "full_drt_comparison_not_accepted_eco",
        "classification": classification,
        "request": request,
        "route_status": route_status,
        "final_status": final_status,
        "route": route,
        "final": final,
        "outputs": output_files,
        "verification": {
            "accepted_eco": False,
            "lec": "not_run",
            "reason": classification.get(
                "reason",
                "full-reroute comparison arm; acceptance requires WNS>=0, DRC=0, and LEC",
            ),
        },
    }
    out = run_dir / "metrics.json"
    with out.open("x") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
