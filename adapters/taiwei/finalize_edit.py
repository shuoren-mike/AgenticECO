#!/usr/bin/env python3
"""Build immutable JSON/STATUS artifacts from one OpenROAD edit transaction."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any


NUMERIC_KEYS = {
    "wns",
    "tns",
    "failing_endpoints",
    "hbt_physical_vias",
    "cross_tier_nets",
    "cross_tier_upper_bottom",
    "cross_tier_upper_io",
    "cross_tier_bottom_io",
    "cross_tier_upper_bottom_io",
    "cross_tier_unknown",
    "mixed_fanout_nets",
    "stdcell_area_upper_um2",
    "stdcell_area_bottom_um2",
    "stdcell_area_unknown_um2",
    "drc_violations",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_tsv(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, value = line.split("\t", 1)
        if key in NUMERIC_KEYS and value != "NA":
            number = float(value)
            data[key] = int(number) if number.is_integer() and key not in {"wns", "tns"} else number
        else:
            data[key] = None if value == "NA" else value
    return data


def parse_power(path: Path) -> dict[str, float] | None:
    if not path.is_file():
        return None
    total = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(
            r"^Total\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+100\.0%\s*$", line
        )
        if match:
            total = {
                "internal_w": float(match.group(1)),
                "switching_w": float(match.group(2)),
                "leakage_w": float(match.group(3)),
                "total_w": float(match.group(4)),
            }
    return total


def load_phase(run_dir: Path, phase: str) -> dict[str, Any] | None:
    path = run_dir / f"{phase}_metrics.tsv"
    if not path.is_file():
        return None
    metrics = parse_tsv(path)
    power_path = Path(metrics["power_report"])
    metrics["power"] = parse_power(power_path)
    if metrics["power"] is None:
        metrics["power_na_reason"] = f"unparseable or missing report: {power_path}"
    return metrics


def parse_native_summary(path: Path) -> dict[str, Any]:
    labels = {
        "Total Power": "total_power_w",
        "WNS": "wns",
        "TNS": "tns",
        "DRC Violations": "drc_violations",
        "FEP Violations": "failing_endpoints",
        "HB VIA Count (Phys)": "hbt_physical_vias",
        "Cross-Tier Nets (All)": "cross_tier_nets",
    }
    metrics: dict[str, Any] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        for label, key in labels.items():
            if line.startswith(label):
                value = line[len(label) :].strip()
                try:
                    number = float(value)
                    metrics[key] = (
                        int(number)
                        if number.is_integer() and key not in {"wns", "tns", "total_power_w"}
                        else number
                    )
                except ValueError:
                    metrics[key] = None
                    metrics[f"{key}_na_reason"] = f"unparseable native value: {value}"
                break
    return {
        "source": str(path.resolve()),
        "source_sha256": sha256(path),
        "quality": "TaiWei native final routed-RC report; reference, not rerun by the edit runner",
        "metrics": metrics,
    }


def load_structure(run_dir: Path, phase: str) -> dict[str, Any] | None:
    path = run_dir / f"{phase}_structure.tsv"
    if not path.is_file():
        return None
    data = parse_tsv(path)
    for key in ("instances", "nets", "iterms", "bterms"):
        if key in data:
            data[key] = int(data[key])
    connectivity = Path(data["connectivity_file"])
    data["connectivity_sha256"] = sha256(connectivity) if connectivity.is_file() else None
    return data


def load_planner_evidence(path: Path, instance: str | None, master: str | None) -> dict[str, Any]:
    record = json.loads(path.read_text(encoding="utf-8"))
    selected = record.get("selected") or {}
    return {
        "path": str(path.resolve()),
        "sha256": sha256(path),
        "planner_valid": bool(record.get("valid")),
        "selected": selected,
        "matches_executed_request": (
            selected.get("instance") == instance and selected.get("target_master") == master
        ),
    }


def write_new(path: Path, content: str) -> None:
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--input-odb", required=True, type=Path)
    parser.add_argument("--input-sdc", required=True, type=Path)
    parser.add_argument("--design-config", required=True, type=Path)
    parser.add_argument("--baseline-drc-report", type=Path)
    parser.add_argument("--baseline-native-summary", type=Path)
    parser.add_argument("--planner-record", type=Path)
    parser.add_argument("--instance")
    parser.add_argument("--master")
    parser.add_argument("--return-code", required=True, type=int)
    parser.add_argument("--openroad-version")
    args = parser.parse_args()

    run_dir = args.run_dir.resolve()
    baseline = load_phase(run_dir, "baseline")
    candidate = load_phase(run_dir, "candidate")
    action_path = run_dir / "action.tsv"
    action = parse_tsv(action_path) if action_path.is_file() else None
    candidate_odb = run_dir / "candidate.odb"
    pre_structure = load_structure(run_dir, "pre")
    post_structure = load_structure(run_dir, "post")
    structural_check_path = run_dir / "structural_check.tsv"
    structural_check = parse_tsv(structural_check_path) if structural_check_path.is_file() else None
    candidates_path = run_dir / "safe_resize_candidates.tsv"
    candidate_count = 0
    if candidates_path.is_file():
        with candidates_path.open(encoding="utf-8", newline="") as stream:
            candidate_count = sum(1 for _ in csv.DictReader(stream, delimiter="\t"))

    result = {
        "schema": "agenticeco.taiwei.m0.v1",
        "status": "completed" if args.return_code == 0 else "failed",
        "return_code": args.return_code,
        "claim_scope": (
            "plumbing_canary_not_signoff"
            if candidate is not None
            else "baseline_observation_only"
        ),
        "input": {
            "odb": str(args.input_odb.resolve()),
            "odb_sha256": sha256(args.input_odb),
            "sdc": str(args.input_sdc.resolve()),
            "sdc_sha256": sha256(args.input_sdc),
            "design_config": str(args.design_config.resolve()),
            "design_config_sha256": sha256(args.design_config),
            "baseline_drc_report": (
                str(args.baseline_drc_report.resolve()) if args.baseline_drc_report else None
            ),
        },
        "tool": {"openroad_version": args.openroad_version},
        "request": {"instance": args.instance, "master": args.master},
        "planner_evidence": (
            load_planner_evidence(args.planner_record, args.instance, args.master)
            if args.planner_record
            else None
        ),
        "action": action,
        "baseline": baseline,
        "native_baseline_reference": (
            parse_native_summary(args.baseline_native_summary)
            if args.baseline_native_summary
            else None
        ),
        "candidate": candidate,
        "safe_candidate_evidence": {
            "path": str(candidates_path) if candidates_path.is_file() else None,
            "sha256": sha256(candidates_path) if candidates_path.is_file() else None,
            "count": candidate_count,
            "source": "OpenROAD report_equiv_cells -all plus physical/instance guards",
        },
        "structural_signature": {
            "pre": pre_structure,
            "post": post_structure,
            "check": structural_check,
            "connectivity_equal": (
                pre_structure is not None
                and post_structure is not None
                and pre_structure.get("connectivity_sha256")
                == post_structure.get("connectivity_sha256")
            ),
        },
        "output": {
            "candidate_odb": str(candidate_odb) if candidate_odb.is_file() else None,
            "candidate_odb_sha256": sha256(candidate_odb) if candidate_odb.is_file() else None,
        },
        "verification": {
            "sta": "provisional" if candidate is not None else "baseline_only",
            "drc": "not_run" if candidate is not None else "input_report_only",
            "lec": "not_run",
            "accepted_eco": False,
            "reason": (
                "the edit runner intentionally omits full DRT and LEC; candidate is never an accepted ECO"
                if candidate is not None
                else "no ECO action requested"
            ),
        },
    }
    write_new(run_dir / "metrics.json", json.dumps(result, indent=2, sort_keys=True) + "\n")
    status = "PASS" if args.return_code == 0 else "FAIL"
    write_new(
        run_dir / "STATUS",
        f"{status}\nreturn_code={args.return_code}\naccepted_eco=false\n"
        f"metrics={run_dir / 'metrics.json'}\n",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
