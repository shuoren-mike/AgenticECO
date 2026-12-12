#!/usr/bin/env python3
"""Build an EQY contract and finalize an AgenticECO TaiWei LEC run."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


SUCCESS_TEXT = "Successfully proved designs equivalent"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_metadata(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    for line in path.read_text().splitlines():
        key, value = line.split("\t", 1)
        data[key] = value
    return data


def read_libraries(path: Path) -> list[Path]:
    return [Path(line.strip()) for line in path.read_text().splitlines() if line.strip()]


def write_eqy(run_dir: Path) -> Path:
    baseline_meta = parse_metadata(run_dir / "baseline_metadata.tsv")
    candidate_meta = parse_metadata(run_dir / "candidate_metadata.tsv")
    if baseline_meta["top"] != candidate_meta["top"]:
        raise ValueError(
            f"top mismatch: {baseline_meta['top']} != {candidate_meta['top']}"
        )

    baseline_libs = read_libraries(run_dir / "baseline_libraries.list")
    candidate_libs = read_libraries(run_dir / "candidate_libraries.list")
    if baseline_libs != candidate_libs:
        raise ValueError("baseline and candidate were exported with different libraries")
    if not baseline_libs or not all(path.is_file() for path in baseline_libs):
        raise ValueError("one or more configured Liberty files do not exist")
    names = " ".join(path.name.lower() for path in baseline_libs)
    if "bottom" not in names or "upper" not in names:
        raise ValueError("configured libraries are not visibly a two-tier set")

    libs = " ".join(str(path) for path in baseline_libs)
    top = baseline_meta["top"]
    config = run_dir / "equivalence.eqy"
    with config.open("x") as stream:
        stream.write(f"[gold]\nread_liberty -ignore_miss_func {libs}\n")
        stream.write(f"read_verilog -sv {run_dir / 'baseline.v'}\n")
        stream.write(f"prep -top {top} -flatten\nmemory_map\n\n")
        stream.write(f"[gate]\nread_liberty -ignore_miss_func {libs}\n")
        stream.write(f"read_verilog -sv {run_dir / 'candidate.v'}\n")
        stream.write(f"prep -top {top} -flatten\nmemory_map\n\n")
        stream.write("[match *]\n")
        stream.write("gate-nomatch _*_.*\n")
        stream.write("gate-nomatch net*\n")
        stream.write("gate-nomatch clone*\n")
        stream.write("gate-nomatch place*\n")
        stream.write("gate-nomatch rebuffer*\n")
        stream.write("gate-nomatch wire*\n\n")
        stream.write("[strategy basic]\nuse sat\ndepth 10\n\n")
        stream.write(
            "[strategy sby]\nuse sby\ndepth 10\nengine smtbmc bitwuzla\n"
        )
    return config


def finalize(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    eqy_log = run_dir / "eqy.log"
    success_count = eqy_log.read_text(errors="replace").count(SUCCESS_TEXT) if eqy_log.exists() else 0
    passed = (
        args.baseline_export_rc == 0
        and args.candidate_export_rc == 0
        and args.eqy_rc == 0
        and success_count > 0
    )

    evidence_names = [
        "request.txt",
        "baseline_openroad.log",
        "candidate_openroad.log",
        "baseline.v",
        "candidate.v",
        "baseline_metadata.tsv",
        "candidate_metadata.tsv",
        "baseline_libraries.list",
        "candidate_libraries.list",
        "equivalence.eqy",
        "eqy.log",
    ]
    hashes = {
        name: sha256(run_dir / name)
        for name in evidence_names
        if (run_dir / name).is_file()
    }
    libraries = read_libraries(run_dir / "baseline_libraries.list")
    manifest = {
        "schema": "agenticeco.taiwei.m05.eqy.v1",
        "status": "PASS" if passed else "FAIL",
        "criterion": SUCCESS_TEXT,
        "criterion_occurrences": success_count,
        "inputs": {
            "baseline_odb": args.baseline_odb,
            "baseline_odb_sha256": sha256(Path(args.baseline_odb)),
            "candidate_odb": args.candidate_odb,
            "candidate_odb_sha256": sha256(Path(args.candidate_odb)),
            "design_config": args.design_config,
            "design_config_sha256": sha256(Path(args.design_config)),
        },
        "tools": {
            "openroad": args.openroad_version,
            "eqy": args.eqy_version,
            "yosys": args.yosys_version,
        },
        "return_codes": {
            "baseline_export": args.baseline_export_rc,
            "candidate_export": args.candidate_export_rc,
            "eqy": args.eqy_rc,
        },
        "netlists": {
            "baseline": parse_metadata(run_dir / "baseline_metadata.tsv"),
            "candidate": parse_metadata(run_dir / "candidate_metadata.tsv"),
        },
        "libraries": [
            {"path": str(path), "sha256": sha256(path)} for path in libraries
        ],
        "evidence_sha256": hashes,
        "claim": (
            "formal functional equivalence proven by EQY"
            if passed
            else "formal equivalence not proven; see preserved logs"
        ),
        "scope": "LEC only; no STA, DRC, or detailed routing was run",
    }
    with (run_dir / "manifest.json").open("x") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    with (run_dir / "STATUS").open("x") as stream:
        stream.write(("PASS\n" if passed else "FAIL\n"))
        stream.write(f"criterion_occurrences={success_count}\n")
        stream.write(f"eqy_return_code={args.eqy_rc}\n")
        stream.write(f"manifest={run_dir / 'manifest.json'}\n")
    return 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("write-eqy", "finalize"))
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--baseline-odb")
    parser.add_argument("--candidate-odb")
    parser.add_argument("--design-config")
    parser.add_argument("--baseline-export-rc", type=int, default=99)
    parser.add_argument("--candidate-export-rc", type=int, default=99)
    parser.add_argument("--eqy-rc", type=int, default=99)
    parser.add_argument("--openroad-version", default="NA")
    parser.add_argument("--eqy-version", default="NA")
    parser.add_argument("--yosys-version", default="NA")
    args = parser.parse_args()
    if args.mode == "write-eqy":
        write_eqy(Path(args.run_dir).resolve())
        return 0
    required = (args.baseline_odb, args.candidate_odb, args.design_config)
    if not all(required):
        parser.error("finalize requires --baseline-odb, --candidate-odb, and --design-config")
    return finalize(args)


if __name__ == "__main__":
    raise SystemExit(main())
