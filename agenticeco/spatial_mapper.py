"""Deterministically map a visual bbox onto hash-bound candidate coordinates."""

from __future__ import annotations

from typing import Any, Mapping
import argparse
import json
import math
import re
import sys


CATALOG_SCHEMA = "agenticeco.spatial_candidate_catalog/v1"
MAPPER_NAME = "spatial_mapper_v1"
TIERS = {"upper", "bottom", "cross_tier"}
REPAIR_SIDES = {
    "pre_hbt", "post_hbt", "split_upper", "split_bottom", "avoid", "unknown"
}
CONCERN_CODES = {
    "routing_congestion", "placement_density", "timing_path_overlap",
    "hbt_cluster", "drc_markers", "routing_geometry_density", "pixel_occupancy",
}


def _exact(value: Any, keys: set[str], where: str) -> Mapping[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        got = sorted(value) if isinstance(value, dict) else type(value).__name__
        raise ValueError(f"{where}: expected exactly {sorted(keys)}, got {got}")
    return value


def _unit(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected number in [0, 1]")
    result = float(value)
    if not 0.0 <= result <= 1.0:
        raise ValueError(f"{where}: expected number in [0, 1]")
    return result


def parse_spatial_catalog(value: Any, candidate_ids: set[str] | None = None) -> Mapping[str, Any]:
    root = _exact(
        value, {"schema", "render_geometry_sha256", "candidates"}, "spatial catalog"
    )
    if root["schema"] != CATALOG_SCHEMA:
        raise ValueError("spatial catalog.schema: unsupported value")
    if not isinstance(root["render_geometry_sha256"], str) or not re.fullmatch(
        r"[0-9a-f]{64}", root["render_geometry_sha256"]
    ):
        raise ValueError("spatial catalog.render_geometry_sha256: expected lowercase SHA-256")
    candidates = root["candidates"]
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("spatial catalog.candidates: expected non-empty array")
    seen: set[str] = set()
    for index, value in enumerate(candidates):
        item = _exact(
            value,
            {"candidate_id", "tier", "x_norm", "y_norm", "repair_side"},
            f"spatial catalog.candidates[{index}]",
        )
        candidate_id = item["candidate_id"]
        if not isinstance(candidate_id, str) or not candidate_id or candidate_id in seen:
            raise ValueError(f"spatial catalog.candidates[{index}].candidate_id: invalid")
        seen.add(candidate_id)
        if item["tier"] not in TIERS:
            raise ValueError(f"spatial catalog.candidates[{index}].tier: unsupported")
        if item["repair_side"] not in REPAIR_SIDES:
            raise ValueError(f"spatial catalog.candidates[{index}].repair_side: unsupported")
        _unit(item["x_norm"], f"spatial catalog.candidates[{index}].x_norm")
        _unit(item["y_norm"], f"spatial catalog.candidates[{index}].y_norm")
    if candidate_ids is not None and seen != candidate_ids:
        raise ValueError("spatial catalog candidate IDs must exactly match the episode allow-list")
    return root


def _distance_to_bbox(x: float, y: float, bbox: list[float]) -> tuple[float, bool]:
    x0, y0, x1, y1 = bbox
    dx = max(x0 - x, 0.0, x - x1)
    dy = max(y0 - y, 0.0, y - y1)
    return math.hypot(dx, dy) / math.sqrt(2.0), dx == 0.0 and dy == 0.0


def map_spatial_risk(catalog: Mapping[str, Any], signals: list[Mapping[str, Any]]) -> dict[str, Any]:
    parse_spatial_catalog(catalog)
    for signal in signals:
        observation_hashes = {
            item["sha256"] for item in signal["observation_artifacts"]
        }
        if catalog["render_geometry_sha256"] not in observation_hashes:
            raise ValueError(
                "visual signal is not bound to the spatial catalog render geometry"
            )
    mapped: list[dict[str, Any]] = []
    usable_count = sum(1 for signal in signals if signal["usable"])
    for candidate in catalog["candidates"]:
        sources: list[dict[str, Any]] = []
        for signal in signals:
            if not signal["usable"]:
                continue
            bbox = [float(value) for value in signal["bbox_norm"]]
            distance, inside = _distance_to_bbox(
                float(candidate["x_norm"]), float(candidate["y_norm"]), bbox
            )
            proximity = max(0.0, 1.0 - distance / 0.25)
            codes = set(signal["evidence_codes"])
            evidence_mode = (
                "whitespace_opportunity"
                if "whitespace" in codes and not (codes & CONCERN_CODES)
                else "spatial_concern"
            )
            base_risk = 1.0 - proximity if evidence_mode == "whitespace_opportunity" else proximity
            visual_tier = signal["tier"]
            tier_match = visual_tier in {"unknown", "cross_tier"} or visual_tier == candidate["tier"]
            tier_factor = 1.0 if tier_match else 0.25
            visual_side = signal["repair_side"]
            side_match = visual_side not in {"unknown", "avoid"} and visual_side == candidate["repair_side"]
            side_factor = 0.5 if side_match else 1.0
            weighted_risk = min(
                1.0,
                float(signal["confidence"]) * base_risk * tier_factor * side_factor,
            )
            sources.append({
                "task_id": signal["task_id"],
                "observation_artifacts": list(signal["observation_artifacts"]),
                "bbox_norm": bbox,
                "candidate_point_norm": [
                    float(candidate["x_norm"]), float(candidate["y_norm"])
                ],
                "inside_bbox": inside,
                "normalized_distance_to_bbox": distance,
                "proximity": proximity,
                "evidence_mode": evidence_mode,
                "tier_match": tier_match,
                "tier_factor": tier_factor,
                "repair_side_match": side_match,
                "repair_side_factor": side_factor,
                "confidence": float(signal["confidence"]),
                "weighted_risk": weighted_risk,
            })
        spatial_risk = (
            sum(source["weighted_risk"] for source in sources) / len(sources)
            if sources else 0.0
        )
        mapped.append({
            "candidate_id": candidate["candidate_id"],
            "spatial_risk": spatial_risk,
            "sources": sources,
        })
    recommended: list[str] = []
    if usable_count and mapped:
        best = min(item["spatial_risk"] for item in mapped)
        recommended = sorted(
            item["candidate_id"]
            for item in mapped
            if abs(item["spatial_risk"] - best) <= 1e-12
        )
    return {
        "algorithm": MAPPER_NAME,
        "usable_visual_signal_count": usable_count,
        "recommended_candidate_ids": recommended,
        "candidates": mapped,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", required=True)
    args = parser.parse_args(argv)
    request = json.loads(open(args.request, encoding="utf-8").read())
    _exact(request, {"spatial_catalog", "visual_signals"}, "mapper request")
    if not isinstance(request["visual_signals"], list):
        raise SystemExit("visual_signals must be an array")
    result = map_spatial_risk(request["spatial_catalog"], request["visual_signals"])
    sys.stdout.write(json.dumps(result, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
