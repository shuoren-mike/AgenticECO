#!/usr/bin/env python3
"""Create an immutable, hash-addressed TaiWei visual observation bundle.

The route process reads a route/routed ODB and refuses checkpoints without
global-route guides.  A separate process reads final ODB + SDC + SPEF for STA.
Both processes use the pinned OpenROAD `save_image -web` headless renderer.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import struct
import sys
from typing import Any, Iterable


SCHEMA = "agenticeco.taiwei_snapshot_bundle/v1"
HERE = Path(__file__).resolve().parent
CORE_ARTIFACTS = {
    "route_geometry.png": ("image/png", "route_odb", "direct_web_render"),
    "route_signal_geometry.png": ("image/png", "route_odb", "direct_web_render"),
    "placement_geometry.png": ("image/png", "route_odb", "direct_web_render"),
    "final_geometry.png": (
        "image/png", "final_odb_sdc_spef_liberty", "direct_web_render"
    ),
    "timing_checks.rpt": (
        "text/plain", "final_odb_sdc_spef_liberty", "direct_sta_report"
    ),
    "render_geometry.tsv": (
        "text/tab-separated-values", "route_odb", "direct_block_bbox_transform"
    ),
}
OPTIONAL_ARTIFACTS = {
    "routing_congestion.csv": (
        "text/csv",
        "route_odb",
        "direct_openroad_heatmap_dump",
        "OpenROAD Routing heat-map provider did not emit a non-empty CSV",
    ),
    "placement_density.csv": (
        "text/csv",
        "route_odb",
        "direct_openroad_heatmap_dump",
        "OpenROAD Placement heat-map provider did not emit a non-empty CSV",
    ),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def input_record(path: Path, role: str) -> dict[str, Any]:
    resolved = path.resolve(strict=True)
    if not resolved.is_file():
        raise ValueError(f"{role}: not a regular file: {resolved}")
    return {
        "role": role,
        "path": str(resolved),
        "size_bytes": resolved.stat().st_size,
        "sha256": sha256_file(resolved),
    }


def run_openroad(
    *,
    openroad: Path,
    script: Path,
    environment: dict[str, str],
    log_prefix: Path,
    timeout_s: int,
) -> dict[str, Any]:
    argv = [str(openroad), "-exit", str(script)]
    env = os.environ.copy()
    env.update(environment)
    # Do not add Xvfb or DISPLAY. `save_image -web` is the supported headless
    # path and does not depend on Qt platform initialization.
    stdout_path = log_prefix.with_suffix(".stdout.log")
    stderr_path = log_prefix.with_suffix(".stderr.log")
    status_path = log_prefix.with_suffix(".status.json")
    try:
        proc = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout_path.write_bytes(exc.stdout or b"")
        stderr_path.write_bytes(exc.stderr or b"")
        status = {
            "argv": argv,
            "shell": False,
            "return_code": None,
            "timed_out": True,
            "timeout_s": timeout_s,
            "stdout": stdout_path.name,
            "stderr": stderr_path.name,
        }
        status_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n")
        raise RuntimeError(
            f"OpenROAD snapshot timed out for {script.name} after {timeout_s}s"
        ) from exc
    stdout_path.write_bytes(proc.stdout)
    stderr_path.write_bytes(proc.stderr)
    status = {
        "argv": argv,
        "shell": False,
        "return_code": proc.returncode,
        "stdout": stdout_path.name,
        "stderr": stderr_path.name,
    }
    status_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n")
    if proc.returncode != 0:
        tail = proc.stderr.decode(errors="replace")[-1500:]
        raise RuntimeError(
            f"OpenROAD snapshot failed for {script.name}, rc={proc.returncode}: {tail}"
        )
    return status


def artifact_record(
    path: Path,
    *,
    media_type: str,
    source: str,
    derivation: str,
) -> dict[str, Any]:
    record = {
        "path": path.name,
        "media_type": media_type,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "source": source,
        "derivation": derivation,
    }
    if media_type == "image/png":
        header = path.read_bytes()[:24]
        if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            raise RuntimeError(f"invalid PNG artifact: {path.name}")
        width, height = struct.unpack(">II", header[16:24])
        record["width_px"] = width
        record["height_px"] = height
    return record


def create_bundle(args: argparse.Namespace) -> Path:
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=False)

    openroad = Path(args.openroad).resolve(strict=True)
    if not openroad.is_file():
        raise ValueError(f"openroad: not a file: {openroad}")
    route_odb = input_record(Path(args.route_odb), "route_odb")
    final_odb = input_record(Path(args.final_odb), "final_odb")
    final_sdc = input_record(Path(args.sdc), "final_sdc")
    final_spef = input_record(Path(args.spef), "final_spef")
    liberty_paths = [Path(path) for path in (args.liberty or [])]
    for directory_text in args.liberty_dir or []:
        directory = Path(directory_text).resolve(strict=True)
        if not directory.is_dir():
            raise ValueError(f"liberty directory is not a directory: {directory}")
        discovered = sorted(directory.glob("*.lib"))
        if not args.include_fake_liberty:
            discovered = [path for path in discovered if "FAKE" not in path.name.upper()]
        liberty_paths.extend(discovered)
    unique_liberty: list[Path] = []
    seen_liberty: set[Path] = set()
    for path in liberty_paths:
        resolved = path.resolve(strict=True)
        if resolved not in seen_liberty:
            seen_liberty.add(resolved)
            unique_liberty.append(resolved)
    if not unique_liberty:
        raise ValueError("at least one --liberty or immediate *.lib from --liberty-dir is required")
    liberty = [
        input_record(path, f"liberty_{index:03d}")
        for index, path in enumerate(unique_liberty)
    ]

    route_script = HERE / "snapshot_route.tcl"
    timing_script = HERE / "snapshot_timing.tcl"
    common = {
        "A4ECO_SNAPSHOT_DIR": str(output),
        "A4ECO_IMAGE_WIDTH": str(args.width),
    }
    route_status = run_openroad(
        openroad=openroad,
        script=route_script,
        environment={**common, "A4ECO_ROUTE_ODB": route_odb["path"]},
        log_prefix=output / "route_openroad",
        timeout_s=args.timeout_s,
    )
    timing_status = run_openroad(
        openroad=openroad,
        script=timing_script,
        environment={
            **common,
            "A4ECO_FINAL_ODB": final_odb["path"],
            "A4ECO_FINAL_SDC": final_sdc["path"],
            "A4ECO_FINAL_SPEF": final_spef["path"],
            "A4ECO_LIBERTY_LIST": "\n".join(item["path"] for item in liberty),
        },
        log_prefix=output / "timing_openroad",
        timeout_s=args.timeout_s,
    )

    artifacts: list[dict[str, Any]] = []
    for name, (media_type, source, derivation) in CORE_ARTIFACTS.items():
        path = output / name
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"required snapshot artifact missing or empty: {name}")
        artifacts.append(
            artifact_record(
                path, media_type=media_type, source=source, derivation=derivation
            )
        )
    image_sizes = {
        (item["width_px"], item["height_px"])
        for item in artifacts if item["media_type"] == "image/png"
    }
    if len(image_sizes) != 1 or next(iter(image_sizes))[0] != args.width:
        raise RuntimeError(
            f"snapshot PNG coordinate frames differ or width is wrong: {sorted(image_sizes)}"
        )

    availability: dict[str, dict[str, Any]] = {
        "routing_congestion_heatmap_image": {
            "status": "NA",
            "reason": (
                "the pinned headless save_image -web renderer does not expose "
                "GUI heat-map layers; use the real CSV when available"
            ),
        },
        "timing_path_overlay_image": {
            "status": "NA",
            "reason": (
                "the pinned headless save_image -web renderer does not render "
                "gui::show_worst_path overlays; timing_checks.rpt is preserved"
            ),
        },
    }
    for name, (media_type, source, derivation, reason) in OPTIONAL_ARTIFACTS.items():
        path = output / name
        key = name.rsplit(".", 1)[0]
        if path.is_file() and path.stat().st_size > 0:
            record = artifact_record(
                path, media_type=media_type, source=source, derivation=derivation
            )
            artifacts.append(record)
            availability[key] = {"status": "available", "artifact": record}
        else:
            availability[key] = {"status": "NA", "reason": reason}

    auxiliary: list[dict[str, Any]] = []
    for path in sorted(output.glob("*_openroad.*")):
        media_type = "application/json" if path.suffix == ".json" else "text/plain"
        auxiliary.append(
            artifact_record(
                path,
                media_type=media_type,
                source="snapshot_runner",
                derivation="execution_receipt",
            )
        )

    manifest = {
        "schema": SCHEMA,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "renderer": {
            "backend": "OpenROAD save_image -web",
            "headless": True,
            "xvfb_used": False,
            "image_width": args.width,
            "openroad_path": str(openroad),
        },
        "inputs": [route_odb, final_odb, final_sdc, final_spef, *liberty],
        "frozen_scripts": [
            input_record(route_script, "route_snapshot_tcl"),
            input_record(timing_script, "timing_snapshot_tcl"),
            input_record(Path(__file__), "snapshot_runner_python"),
        ],
        "commands": [route_status, timing_status],
        "artifacts": sorted(artifacts, key=lambda item: item["path"]),
        "auxiliary_artifacts": sorted(auxiliary, key=lambda item: item["path"]),
        "availability": availability,
        "truth_policy": "missing visual or metric data is NA plus reason; no synthetic substitute",
    }
    manifest_path = output / "snapshot_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest_path


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openroad", required=True, help="pinned TaiWei OpenROAD binary")
    parser.add_argument("--route-odb", required=True, help="route/routed ODB with guides")
    parser.add_argument("--final-odb", required=True, help="final ODB for STA-bound view")
    parser.add_argument("--sdc", required=True, help="SDC matching --final-odb")
    parser.add_argument("--spef", required=True, help="SPEF matching --final-odb")
    parser.add_argument(
        "--liberty",
        action="append",
        help="Liberty used by the final checkpoint; repeat for every upper/bottom library",
    )
    parser.add_argument(
        "--liberty-dir",
        action="append",
        help=(
            "directory whose immediate non-FAKE *.lib files are loaded; repeat for "
            "upper/bottom"
        ),
    )
    parser.add_argument(
        "--include-fake-liberty",
        action="store_true",
        help="also load files with FAKE in their filename from --liberty-dir",
    )
    parser.add_argument("--output-dir", required=True, help="new, non-existing bundle directory")
    parser.add_argument("--width", type=int, default=1600)
    parser.add_argument("--timeout-s", type=int, default=300)
    args = parser.parse_args(argv)
    if not 256 <= args.width <= 16384:
        parser.error("--width must be in [256, 16384]")
    if args.timeout_s < 1:
        parser.error("--timeout-s must be positive")
    return args


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        manifest = create_bundle(args)
    except Exception as exc:
        output = Path(args.output_dir).resolve()
        if output.is_dir():
            failure_path = output / "FAILED.json"
            if not failure_path.exists():
                failure_path.write_text(json.dumps({
                    "schema": "agenticeco.taiwei_snapshot_failure/v1",
                    "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "exception_type": type(exc).__name__,
                    "message": str(exc),
                    "partial_artifacts_preserved": True,
                }, indent=2, sort_keys=True) + "\n")
        print(f"snapshot bundle failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
