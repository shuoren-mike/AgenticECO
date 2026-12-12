#!/usr/bin/env python3
"""Create a deterministic spatial image-control with immutable provenance."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Iterable

from PIL import Image


SCHEMA = "agenticeco.visual_derangement/v1"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(path_text: str, expected: str, label: str) -> Path:
    path = Path(path_text).resolve(strict=True)
    if not path.is_file() or sha256_file(path) != expected:
        raise ValueError(f"{label}: missing or SHA-256 mismatch")
    return path


def transform_image(source: Path, destination: Path, method: str) -> tuple[int, int]:
    with Image.open(source) as image:
        operation = {
            "rotate180": Image.Transpose.ROTATE_180,
            "flip_horizontal": Image.Transpose.FLIP_LEFT_RIGHT,
        }[method]
        transformed = image.transpose(operation)
        transformed.save(destination, format="PNG")
        return transformed.size


def create(args: argparse.Namespace) -> Path:
    placement = checked(args.placement_image, args.placement_sha256, "placement image")
    routing = checked(args.routing_image, args.routing_sha256, "routing image")
    geometry = checked(args.geometry, args.geometry_sha256, "render geometry")
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=False)
    placement_out = output / f"placement_geometry.deranged_{args.method}.png"
    routing_out = output / f"route_signal_geometry.deranged_{args.method}.png"
    placement_size = transform_image(placement, placement_out, args.method)
    routing_size = transform_image(routing, routing_out, args.method)
    if placement_size != routing_size:
        raise RuntimeError("input image coordinate frames differ")
    manifest = {
        "schema": SCHEMA,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "method": f"{args.method}_both_images_keep_original_coordinate_transform",
        "causal_intent": (
            "break pixel-to-candidate alignment while holding analyzer, geometry and "
            "candidate catalog fixed"
        ),
        "source_sha256": sha256_file(Path(__file__)),
        "geometry": {
            "path": str(geometry),
            "sha256": args.geometry_sha256,
        },
        "inputs": [
            {"role": "placement", "path": str(placement), "sha256": args.placement_sha256},
            {"role": "routing", "path": str(routing), "sha256": args.routing_sha256},
        ],
        "outputs": [
            {"role": "placement", "path": placement_out.name,
             "sha256": sha256_file(placement_out), "width_px": placement_size[0],
             "height_px": placement_size[1]},
            {"role": "routing", "path": routing_out.name,
             "sha256": sha256_file(routing_out), "width_px": routing_size[0],
             "height_px": routing_size[1]},
        ],
    }
    manifest_path = output / "derangement_manifest.json"
    descriptor = os.open(manifest_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return manifest_path


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--placement-image", required=True)
    parser.add_argument("--placement-sha256", required=True)
    parser.add_argument("--routing-image", required=True)
    parser.add_argument("--routing-sha256", required=True)
    parser.add_argument("--geometry", required=True)
    parser.add_argument("--geometry-sha256", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument(
        "--method", choices=("flip_horizontal", "rotate180"), required=True
    )
    args = parser.parse_args(argv)
    for name in ("placement_sha256", "routing_sha256", "geometry_sha256"):
        value = getattr(args, name)
        if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
            parser.error(f"--{name.replace('_', '-')} must be a lowercase SHA-256")
    return args


def main(argv: Iterable[str] | None = None) -> int:
    try:
        path = create(parse_args(argv))
    except Exception as exc:
        print(f"deranged control failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
