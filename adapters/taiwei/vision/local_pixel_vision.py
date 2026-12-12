#!/usr/bin/env python3
"""Pure-local deterministic spatial observation from TaiWei PNG snapshots.

No image bytes leave the machine.  The analyzer never reads candidates or ECO
actions.  It scans placement/routing pixels for a high-density hotspot or a
low-occupancy whitespace window and emits only the strict raw visual contract;
the separate hash-bound spatial mapper is the sole candidate-selection seam.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Iterable
import warnings

import numpy as np
from PIL import Image


REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from agenticeco.visual_schema import (  # noqa: E402
    VISUAL_SCHEMA_VERSION,
    parse_visual_specialist_result,
)


ENGINE = "local_pixel_vision_v1_numpy_occupancy_edge"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checked_file(path_text: str, expected_sha: str, label: str) -> Path:
    path = Path(path_text).resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"{label}: not a regular file: {path}")
    if sha256_file(path) != expected_sha:
        raise ValueError(f"{label}: SHA-256 mismatch")
    return path


def parse_geometry(path: Path) -> dict[str, Any]:
    lines = path.read_text(encoding="utf-8").splitlines()
    expected = [
        "x0_um", "y0_um", "x1_um", "y1_um", "image_origin", "x_norm", "y_norm"
    ]
    if len(lines) != 2 or lines[0].split("\t") != expected:
        raise ValueError("render_geometry.tsv: invalid exact header/row count")
    fields = lines[1].split("\t")
    if len(fields) != 7:
        raise ValueError("render_geometry.tsv: invalid row")
    x0, y0, x1, y1 = (float(value) for value in fields[:4])
    if not x0 < x1 or not y0 < y1 or fields[4:] != [
        "top_left", "(x-x0)/(x1-x0)", "1-(y-y0)/(y1-y0)"
    ]:
        raise ValueError("render_geometry.tsv: unsupported transform")
    return {
        "die_bbox_um": [x0, y0, x1, y1],
        "image_origin": "top_left",
        "x_norm": fields[5],
        "y_norm": fields[6],
    }


def load_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore", message="Palette images with Transparency.*", category=UserWarning
            )
            image.load()
            return np.asarray(image.convert("RGB"), dtype=np.uint8)


def integral_sum(array: np.ndarray) -> np.ndarray:
    return np.pad(array.astype(np.float64), ((1, 0), (1, 0))).cumsum(0).cumsum(1)


def window_mean(integral: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> float:
    total = integral[y1, x1] - integral[y0, x1] - integral[y1, x0] + integral[y0, x0]
    return float(total) / ((x1 - x0) * (y1 - y0))


def analyze_pixels(
    placement_rgb: np.ndarray,
    routing_rgb: np.ndarray,
    *,
    mode: str,
    window_fraction: float,
    nonblack_threshold: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if placement_rgb.shape != routing_rgb.shape or placement_rgb.ndim != 3:
        raise ValueError("placement/routing images must have identical RGB dimensions")
    height, width, _ = placement_rgb.shape
    if min(height, width) < 32:
        raise ValueError("images are too small for spatial scanning")
    placement = placement_rgb.max(axis=2) > nonblack_threshold
    routing = routing_rgb.max(axis=2) > nonblack_threshold
    routing_edges = np.zeros_like(routing, dtype=bool)
    routing_edges[:, 1:] |= routing[:, 1:] != routing[:, :-1]
    routing_edges[1:, :] |= routing[1:, :] != routing[:-1, :]
    integrals = [integral_sum(value) for value in (placement, routing, routing_edges)]

    window_w = max(16, min(width, int(round(width * window_fraction))))
    window_h = max(16, min(height, int(round(height * window_fraction))))
    stride_x = max(4, window_w // 4)
    stride_y = max(4, window_h // 4)
    xs = list(range(0, max(1, width - window_w + 1), stride_x))
    ys = list(range(0, max(1, height - window_h + 1), stride_y))
    if xs[-1] != width - window_w:
        xs.append(width - window_w)
    if ys[-1] != height - window_h:
        ys.append(height - window_h)

    scored: list[tuple[float, int, int, float, float, float]] = []
    for y0 in ys:
        for x0 in xs:
            x1, y1 = x0 + window_w, y0 + window_h
            place_occ, route_occ, edge_density = (
                window_mean(integral, x0, y0, x1, y1) for integral in integrals
            )
            if mode == "hotspot":
                score = 0.25 * place_occ + 0.55 * route_occ + 0.20 * edge_density
            else:
                score = 1.0 - (0.8 * place_occ + 0.2 * route_occ)
            scored.append((score, x0, y0, place_occ, route_occ, edge_density))
    best = max(scored, key=lambda item: (item[0], -item[2], -item[1]))
    scores = np.asarray([item[0] for item in scored], dtype=np.float64)
    contrast = float((best[0] - scores.mean()) / (scores.std() + 1e-12))
    confidence = max(0.0, min(1.0, contrast / 4.0))
    usable = bool((placement.any() or routing.any()) and confidence >= 0.05)
    x0, y0 = best[1], best[2]
    bbox = [x0 / width, y0 / height, (x0 + window_w) / width, (y0 + window_h) / height]
    assessment = {
        "usable": usable,
        "tier": "unknown",
        "bbox_norm": bbox if usable else [0.0, 0.0, 1.0, 1.0],
        "repair_side": "unknown",
        "confidence": confidence if usable else 0.0,
        "evidence_codes": (
            ["routing_geometry_density", "pixel_occupancy"]
            if usable and mode == "hotspot"
            else ["whitespace"] if usable
            else ["insufficient_visual_evidence"]
        ),
    }
    diagnostic = {
        "engine": ENGINE,
        "mode": mode,
        "image_width": width,
        "image_height": height,
        "window_width": window_w,
        "window_height": window_h,
        "stride_x": stride_x,
        "stride_y": stride_y,
        "window_count": len(scored),
        "best_score": best[0],
        "score_mean": float(scores.mean()),
        "score_stddev": float(scores.std()),
        "contrast": contrast,
        "best_placement_occupancy": best[3],
        "best_routing_occupancy": best[4],
        "best_routing_edge_density": best[5],
        "bbox_norm_image_top_left": bbox,
    }
    return assessment, diagnostic


def create_result(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any]]:
    placement = checked_file(
        args.placement_image, args.placement_sha256, "placement image"
    )
    routing = checked_file(args.routing_image, args.routing_sha256, "routing image")
    geometry_path = checked_file(args.geometry, args.geometry_sha256, "render geometry")
    geometry = parse_geometry(geometry_path)
    assessment, diagnostic = analyze_pixels(
        load_rgb(placement),
        load_rgb(routing),
        mode=args.mode,
        window_fraction=args.window_fraction,
        nonblack_threshold=args.nonblack_threshold,
    )
    observations = [
        {"artifact_id": args.placement_artifact_id, "sha256": args.placement_sha256},
        {"artifact_id": args.routing_artifact_id, "sha256": args.routing_sha256},
        {"artifact_id": args.geometry_artifact_id, "sha256": args.geometry_sha256},
    ]
    configuration = {
        "engine": ENGINE,
        "mode": args.mode,
        "window_fraction": args.window_fraction,
        "nonblack_threshold": args.nonblack_threshold,
        "observation_artifacts": observations,
        "geometry": geometry,
    }
    configuration_sha = hashlib.sha256(
        json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    result = {
        "schema": VISUAL_SCHEMA_VERSION,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "task_id": args.task_id,
        "role": args.role,
        "observation_artifacts": observations,
        "visual_assessment": assessment,
        "provider_provenance": {
            "provider": "AgenticECO local pixel analyzer",
            "execution_mode": "local deterministic pixel analyzer",
            "task_path": args.task_path,
            "engine": ENGINE,
            "configuration_sha256": configuration_sha,
            "source_sha256": sha256_file(Path(__file__)),
            "method": "deterministic sliding-window occupancy and edge-density scan",
            "data_export": False,
            "authorization": "not required; local filesystem only",
        },
    }
    parse_visual_specialist_result(
        result, expected_task_id=args.task_id, expected_role=args.role
    )
    diagnostic.update({
        "schema": "agenticeco.local_pixel_vision_diagnostic/v1",
        "configuration": configuration,
        "configuration_sha256": configuration_sha,
        "source_sha256": result["provider_provenance"]["source_sha256"],
    })
    return result, diagnostic


def write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--placement-image", required=True)
    parser.add_argument("--placement-sha256", required=True)
    parser.add_argument("--placement-artifact-id", required=True)
    parser.add_argument("--routing-image", required=True)
    parser.add_argument("--routing-sha256", required=True)
    parser.add_argument("--routing-artifact-id", required=True)
    parser.add_argument("--geometry", required=True)
    parser.add_argument("--geometry-sha256", required=True)
    parser.add_argument("--geometry-artifact-id", required=True)
    parser.add_argument("--mode", choices=("hotspot", "whitespace"), required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--role", required=True)
    parser.add_argument("--task-path", default="local://pixel_vision")
    parser.add_argument("--output", required=True)
    parser.add_argument("--diagnostic-output")
    parser.add_argument("--window-fraction", type=float, default=0.18)
    parser.add_argument("--nonblack-threshold", type=int, default=8)
    args = parser.parse_args(argv)
    for name in ("placement_sha256", "routing_sha256", "geometry_sha256"):
        digest = getattr(args, name)
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            parser.error(f"--{name.replace('_', '-')} must be a lowercase SHA-256")
    if not 0.05 <= args.window_fraction <= 0.5:
        parser.error("--window-fraction must be in [0.05, 0.5]")
    if not 0 <= args.nonblack_threshold <= 254:
        parser.error("--nonblack-threshold must be in [0, 254]")
    return args


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        result, diagnostic = create_result(args)
        write_new(
            Path(args.output),
            (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
        if args.diagnostic_output:
            write_new(
                Path(args.diagnostic_output),
                (json.dumps(diagnostic, indent=2, sort_keys=True) + "\n").encode("utf-8"),
            )
    except Exception as exc:
        print(f"local pixel vision failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(Path(args.output).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
