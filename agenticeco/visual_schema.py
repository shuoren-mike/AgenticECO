"""Strict, instance-name-free contract for a screenshot vision specialist."""

from __future__ import annotations

from typing import Any, Mapping
import re


VISUAL_SCHEMA_VERSION = "agenticeco.visual_specialist_result/v1"
TIERS = {"upper", "bottom", "cross_tier", "unknown"}
REPAIR_SIDES = {
    "pre_hbt", "post_hbt", "split_upper", "split_bottom", "avoid", "unknown"
}
EVIDENCE_CODES = {
    "routing_congestion", "placement_density", "timing_path_overlap",
    "hbt_cluster", "whitespace", "drc_markers", "routing_geometry_density",
    "pixel_occupancy", "insufficient_visual_evidence",
}


def _exact(value: Any, keys: set[str], where: str) -> Mapping[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        got = sorted(value) if isinstance(value, dict) else type(value).__name__
        raise ValueError(f"{where}: expected exactly {sorted(keys)}, got {got}")
    return value


def _digest(value: Any, where: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError(f"{where}: expected lowercase SHA-256")
    return value


def _confidence(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected number in [0, 1]")
    result = float(value)
    if not 0.0 <= result <= 1.0:
        raise ValueError(f"{where}: expected number in [0, 1]")
    return result


def parse_visual_specialist_result(
    value: Any,
    *,
    expected_task_id: str,
    expected_role: str,
    where: str = "visual specialist result",
) -> Mapping[str, Any]:
    """Validate raw vision with no candidate or cell/master/net identifiers."""
    root = _exact(value, {
        "schema", "generated_utc", "task_id", "role", "observation_artifacts",
        "visual_assessment", "provider_provenance",
    }, where)
    if root["schema"] != VISUAL_SCHEMA_VERSION:
        raise ValueError(f"{where}.schema: unsupported value")
    if root["task_id"] != expected_task_id or root["role"] != expected_role:
        raise ValueError(f"{where}: task_id/role does not match the dispatched task")
    if not isinstance(root["generated_utc"], str) or not root["generated_utc"]:
        raise ValueError(f"{where}.generated_utc: expected non-empty string")

    observations = root["observation_artifacts"]
    if not isinstance(observations, list) or not observations:
        raise ValueError(f"{where}.observation_artifacts: expected non-empty array")
    seen_observations: set[str] = set()
    for index, item in enumerate(observations):
        obs = _exact(item, {"artifact_id", "sha256"}, f"{where}.observation_artifacts[{index}]")
        if not isinstance(obs["artifact_id"], str) or not obs["artifact_id"]:
            raise ValueError(f"{where}.observation_artifacts[{index}].artifact_id: invalid")
        if obs["artifact_id"] in seen_observations:
            raise ValueError(f"{where}.observation_artifacts: duplicate artifact_id")
        seen_observations.add(obs["artifact_id"])
        _digest(obs["sha256"], f"{where}.observation_artifacts[{index}].sha256")

    assessment = _exact(root["visual_assessment"], {
        "usable", "tier", "bbox_norm", "repair_side", "confidence", "evidence_codes"
    }, f"{where}.visual_assessment")
    if not isinstance(assessment["usable"], bool):
        raise ValueError(f"{where}.visual_assessment.usable: expected boolean")
    if assessment["tier"] not in TIERS:
        raise ValueError(f"{where}.visual_assessment.tier: unsupported value")
    if assessment["repair_side"] not in REPAIR_SIDES:
        raise ValueError(f"{where}.visual_assessment.repair_side: unsupported value")
    _confidence(assessment["confidence"], f"{where}.visual_assessment.confidence")
    bbox = assessment["bbox_norm"]
    if not isinstance(bbox, list) or len(bbox) != 4:
        raise ValueError(f"{where}.visual_assessment.bbox_norm: expected four numbers")
    coords = [_confidence(coord, f"{where}.visual_assessment.bbox_norm") for coord in bbox]
    if coords[0] > coords[2] or coords[1] > coords[3]:
        raise ValueError(f"{where}.visual_assessment.bbox_norm: corners are reversed")
    codes = assessment["evidence_codes"]
    if not isinstance(codes, list) or not codes or not all(code in EVIDENCE_CODES for code in codes):
        raise ValueError(f"{where}.visual_assessment.evidence_codes: unsupported value")
    if len(set(codes)) != len(codes):
        raise ValueError(f"{where}.visual_assessment.evidence_codes: duplicates")

    provenance = _exact(root["provider_provenance"], {
        "provider", "execution_mode", "task_path", "engine", "configuration_sha256",
        "source_sha256", "method", "data_export", "authorization",
    }, f"{where}.provider_provenance")
    for key in (
        "provider", "execution_mode", "task_path", "engine", "method", "authorization"
    ):
        if not isinstance(provenance[key], str) or not provenance[key]:
            raise ValueError(f"{where}.provider_provenance.{key}: expected non-empty string")
    _digest(
        provenance["configuration_sha256"],
        f"{where}.provider_provenance.configuration_sha256",
    )
    _digest(provenance["source_sha256"], f"{where}.provider_provenance.source_sha256")
    if not isinstance(provenance["data_export"], bool):
        raise ValueError(f"{where}.provider_provenance.data_export: expected boolean")
    return root


def visual_ranking_signal(value: Mapping[str, Any]) -> dict[str, Any]:
    assessment = value["visual_assessment"]
    return {
        "kind": "visual_bbox_v1",
        "observation_artifacts": list(value["observation_artifacts"]),
        "tier": assessment["tier"],
        "bbox_norm": list(assessment["bbox_norm"]),
        "repair_side": assessment["repair_side"],
        "confidence": float(assessment["confidence"]),
        "usable": assessment["usable"],
        "evidence_codes": list(assessment["evidence_codes"]),
    }
